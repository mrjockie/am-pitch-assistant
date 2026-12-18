"""'Ask the knowledge base': retrieve passages, let the strong model answer from them only,
and enforce grounding in code (citations must point to passages that were actually retrieved).
"""
from __future__ import annotations

import re
import uuid
from dataclasses import dataclass, field

from sqlalchemy.orm import Session

from app.services.llm.client import CallContext, get_llm
from app.services.llm.schemas import KBAnswer
from app.services.search import SearchFilters, SearchHit, search


@dataclass
class QAResult:
    answer_found: bool
    answer: str
    citations: list[SearchHit]
    passages: list[SearchHit]
    dropped_citations: list[str] = field(default_factory=list)


def format_passages(hits: list[SearchHit]) -> str:
    blocks = []
    for i, h in enumerate(hits, start=1):
        blocks.append(f'<passage id="P{i}" source="{h.citation_label()}">\n{h.text}\n</passage>')
    return "\n\n".join(blocks)


def validate_citations(cited: list[str], hits: list[SearchHit]) -> tuple[list[SearchHit], list[str]]:
    """Map 'P3'-style ids to hits. Ids that do not exist in the retrieved set are dropped and reported."""
    valid: list[SearchHit] = []
    dropped: list[str] = []
    seen: set[int] = set()
    for c in cited:
        m = re.fullmatch(r"\s*P?(\d+)\s*", str(c))
        idx = int(m.group(1)) if m else -1
        if 1 <= idx <= len(hits):
            if idx not in seen:
                seen.add(idx)
                valid.append(hits[idx - 1])
        else:
            dropped.append(str(c))
    return valid, dropped


def ask(db: Session, question: str, filters: SearchFilters | None = None, k: int = 8, user_id: uuid.UUID | None = None) -> QAResult:
    hits = search(db, question, k=k, filters=filters)
    if not hits:
        return QAResult(False, "No current toolkit content matches this question. The knowledge base has no answer.", [], [])
    out = get_llm().structured(
        "kb_answer", KBAnswer, CallContext(user_id=user_id), question=question, passages=format_passages(hits)
    )
    citations, dropped = validate_citations(out.citations, hits)
    answer_found = out.answer_found
    if answer_found and not citations:
        # A "found" answer with no valid citation is not grounded: refuse to present it as fact.
        answer_found = False
        out.answer = "The model gave an answer without a valid toolkit citation, so it was withheld. " \
                     "Try rephrasing the question or check that the right toolkit is uploaded."
    return QAResult(answer_found, out.answer, citations, hits, dropped)

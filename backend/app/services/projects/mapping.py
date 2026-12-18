"""Map problem statements to products in the knowledge base.

Grounding is enforced in code, not only in the prompt:
- each problem only sees passages retrieved for it; a cited passage id outside that set is dropped;
- the product is taken from the cited passage's toolkit, never from the model's text;
- a problem with no valid citation becomes a gap (no product invented).
"""
from __future__ import annotations

import html
import re
import uuid
from dataclasses import dataclass, field

from sqlalchemy import delete
from sqlalchemy.orm import Session

from app.models import PitchProject, ProblemStatement, SolutionMapping
from app.services.glossary import translations as glossary_translations
from app.services.llm.client import CallContext, get_llm
from app.services.llm.schemas import SolutionMappingOut
from app.services.search import SearchFilters, SearchHit, search

PASSAGES_PER_PROBLEM = 6
PROBLEMS_PER_CALL = 6


def citation_snapshot(hit: SearchHit) -> dict:
    """What the UI needs to show a citation, frozen at mapping time (toolkits get new versions later)."""
    return {
        "chunk_id": str(hit.chunk_id), "toolkit_version_id": str(hit.toolkit_version_id),
        "version_no": hit.version_no, "filename": hit.filename, "location": hit.location,
        "label": hit.citation_label(), "excerpt": hit.text[:600],
    }


def retrieval_query(db: Session, problem: ProblemStatement, project: PitchProject) -> tuple[str, list[str]]:
    """Problem + persona + industry, plus glossary translations so ID and EN toolkits are both found."""
    base = " ".join(x for x in [problem.statement, project.persona or "", project.industry or ""] if x)
    extra = glossary_translations(db, base)
    return (f"{base} ({'; '.join(extra)})" if extra else base), extra


@dataclass
class _Batch:
    text: str
    qids: dict[str, ProblemStatement] = field(default_factory=dict)
    candidates: dict[str, dict[str, SearchHit]] = field(default_factory=dict)  # qid -> {pid: hit}


def build_batch(db: Session, project: PitchProject, problems: list[ProblemStatement]) -> _Batch:
    batch = _Batch(text="")
    pid_of: dict[uuid.UUID, str] = {}
    blocks = []
    for i, p in enumerate(problems, start=1):
        qid = f"Q{i}"
        batch.qids[qid] = p
        query, extra = retrieval_query(db, p, project)
        hits = search(db, query, k=PASSAGES_PER_PROBLEM, filters=SearchFilters())
        translations = "; ".join(extra)
        cands: dict[str, SearchHit] = {}
        passages = []
        for h in hits:
            pid = pid_of.setdefault(h.chunk_id, f"P{len(pid_of) + 1}")
            cands[pid] = h
            passages.append(
                f'<passage id="{pid}" product="{html.escape(h.product_name, quote=True)}" '
                f'source="{html.escape(h.citation_label(), quote=True)}">\n{h.text}\n</passage>'
            )
        batch.candidates[qid] = cands
        blocks.append(
            f'<problem id="{qid}">\n<statement>{p.statement}</statement>\n'
            f"<persona_relevance>{p.persona_relevance or ''}</persona_relevance>\n"
            + (f"<glossary_translations>{translations}</glossary_translations>\n" if translations else "")
            + ("\n".join(passages) if passages else "(no passages found)")
            + "\n</problem>"
        )
    batch.text = "\n\n".join(blocks)
    return batch


def apply_mapping(db: Session, batch: _Batch, out: SolutionMappingOut) -> dict:
    """Validate the model's answer against the candidate passages and store AI mappings."""
    stats = {"mapped": 0, "gaps": 0, "dropped_citations": 0}
    by_qid = {m.problem_id.strip(): m for m in out.mappings}
    for qid, problem in batch.qids.items():
        # AI mappings are recomputed; products the AM added by hand are kept.
        db.execute(delete(SolutionMapping).where(SolutionMapping.problem_id == problem.id, SolutionMapping.origin == "ai"))
        m = by_qid.get(qid)
        cands = batch.candidates.get(qid, {})
        grouped: dict[uuid.UUID, dict] = {}
        for match in (m.products if m else []):
            valid_hits = []
            for raw in match.passage_ids:
                pid = raw.strip().strip("[]")
                if not re.fullmatch(r"P\d+", pid):
                    pid = f"P{pid}" if pid.isdigit() else pid
                hit = cands.get(pid)
                if hit is None:
                    stats["dropped_citations"] += 1
                    continue
                valid_hits.append(hit)
            # One product per toolkit; if the model mixed toolkits in one entry, split by toolkit.
            for hit in valid_hits:
                g = grouped.setdefault(hit.toolkit_id, {"product": hit.product_name, "hits": [], "rationale": [],
                                                        "fit": match.fit})
                if hit.chunk_id not in {h.chunk_id for h in g["hits"]}:
                    g["hits"].append(hit)
                if match.rationale and match.rationale not in g["rationale"]:
                    g["rationale"].append(match.rationale)
                if match.fit == "strong":
                    g["fit"] = "strong"
        existing_am = {mp.toolkit_id for mp in problem.mappings if mp.origin == "am"}
        for toolkit_id, g in grouped.items():
            if toolkit_id in existing_am:
                continue
            db.add(SolutionMapping(
                problem_id=problem.id, toolkit_id=toolkit_id, product_name=g["product"],
                rationale=" ".join(g["rationale"]) or None, fit=g["fit"] if g["fit"] in ("strong", "partial") else "partial",
                citations=[citation_snapshot(h) for h in g["hits"]], origin="ai", selected=True,
            ))
        if grouped:
            stats["mapped"] += 1
            problem.gap_note = None
        else:
            stats["gaps"] += 1
            problem.gap_note = (m.gap_note if m and m.gap_note else None) or "No product in the knowledge base matches this problem."
        problem.mapping_status = "done"
    db.flush()
    return stats


def map_problems(db: Session, project: PitchProject, problems: list[ProblemStatement],
                 ctx: CallContext | None = None) -> dict:
    """Map problems in batches (one strong-model call per batch). Commits nothing: the caller does."""
    totals = {"mapped": 0, "gaps": 0, "dropped_citations": 0}
    llm = get_llm()
    for start in range(0, len(problems), PROBLEMS_PER_CALL):
        chunk = problems[start:start + PROBLEMS_PER_CALL]
        batch = build_batch(db, project, chunk)
        out = llm.structured(
            "solution_mapping", SolutionMappingOut, ctx,
            client_name=project.client_name, persona=project.persona or "(not specified)",
            industry=project.industry or "(not specified)", problems=batch.text,
        )
        for k, v in apply_mapping(db, batch, out).items():
            totals[k] += v
    db.expire_all()
    return totals


def manual_mapping(db: Session, project: PitchProject, problem: ProblemStatement, toolkit_id: uuid.UUID,
                   rationale: str | None) -> SolutionMapping:
    """AM adds a product by hand. We still attach the best-matching toolkit passages as citations, so
    every product claim stays traceable; if the toolkit is not searchable, the request is refused."""
    hits = search(db, retrieval_query(db, problem, project)[0], k=2, filters=SearchFilters(toolkit_ids=[toolkit_id]))
    if not hits:
        raise LookupError("This product has no searchable toolkit (not ready, retired or expired).")
    existing = next((m for m in problem.mappings if m.toolkit_id == toolkit_id), None)
    if existing:
        existing.selected = True
        if rationale:
            existing.rationale = rationale
        return existing
    mp = SolutionMapping(
        problem_id=problem.id, toolkit_id=toolkit_id, product_name=hits[0].product_name,
        rationale=rationale or None, fit="partial", citations=[citation_snapshot(h) for h in hits],
        origin="am", selected=True,
    )
    db.add(mp)
    problem.gap_note = None
    db.flush()
    return mp

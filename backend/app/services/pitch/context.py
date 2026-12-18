"""Everything a generator may use, collected once and numbered for citation:

- Q1..Qn  confirmed (relevant) problems, in the AM's rank order
- S#      external sources (numbered as in the UI) behind client facts
- P1..Pn  toolkit passages of the selected products (the only allowed basis for product claims)

Confidential material (served / not-relevant problems, competitor names, decision reasons, meeting notes) is
never put into a context, so it cannot reach generated slides or scripts.
"""
from __future__ import annotations

import json
import re
import uuid
from dataclasses import dataclass, field

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Chunk, GlossaryTerm, PitchProject, Toolkit
from app.services.search import SearchFilters, search

LANGUAGE_NAMES = {"id": "Bahasa Indonesia", "en": "English"}
EXTRA_PASSAGES_PER_PRODUCT = 3
EXTRA_QUERY = "implementation roadmap proof of concept pilot business impact results integration data privacy compliance"


@dataclass
class PitchContext:
    project_id: uuid.UUID
    client_name: str
    industry: str
    persona: str
    pitch_length: int
    language: str
    problems: list[dict] = field(default_factory=list)  # {qid, id, statement, evidence, persona_relevance, sids, products, gap_note}
    sources: dict[str, dict] = field(default_factory=dict)  # sid -> {id, url, title, publisher, retrieved_at}
    passages: dict[str, dict] = field(default_factory=dict)  # pid -> {chunk_id, toolkit_id, product_name, label, location, text}
    products: dict[str, uuid.UUID] = field(default_factory=dict)  # selected product name -> toolkit id
    overview: str = ""
    industry_context: list[str] = field(default_factory=list)
    glossary: list[dict] = field(default_factory=list)
    competitor_names: list[str] = field(default_factory=list)  # for the confidentiality filter only
    lessons: str = ""  # Phase 5: guidance from earlier outcomes and ratings (services/learning.py)

    @property
    def language_name(self) -> str:
        return LANGUAGE_NAMES.get(self.language, "English")

    def problems_text(self) -> str:
        lines = []
        for p in self.problems:
            sids = " ".join(f"[{s}]" for s in p["sids"])
            products = ", ".join(p["products"]) or f"GAP — {p['gap_note'] or 'no product in the knowledge base'}"
            lines.append(f"{p['qid']}: {p['statement']} {sids}\n    Evidence: {p['evidence'] or '-'}\n"
                         f"    Why it matters to the persona: {p['persona_relevance'] or '-'}\n    Selected products: {products}")
        return "\n".join(lines) or "(none)"

    def passages_text(self) -> str:
        return "\n\n".join(
            f'<passage id="{pid}" product="{p["product_name"]}" source="{p["label"]}">\n{p["text"]}\n</passage>'
            for pid, p in self.passages.items()
        ) or "(none)"

    def context_text(self) -> str:
        lines = [f"Client overview: {self.overview or '(not available)'}"]
        lines += [f"- {c}" for c in self.industry_context]
        lines.append("External sources:")
        lines += [f"{sid}: {s['title'] or s['url']} ({s['publisher'] or ''}, retrieved {s['retrieved_at'][:10]})"
                  for sid, s in self.sources.items()]
        return "\n".join(lines)

    def glossary_text(self) -> str:
        return "\n".join(
            f"- {g['term_en']} → {'keep' if g['keep_as_is'] else g['term_id']}" for g in self.glossary
        ) or "(none)"

    def base_vars(self) -> dict:
        return dict(client_name=self.client_name, industry=self.industry or "(not specified)",
                    persona=self.persona or "(not specified)", pitch_length=str(self.pitch_length),
                    language_name=self.language_name, glossary=self.glossary_text(), passages=self.passages_text(),
                    lessons=self.lessons or "(no lessons yet)")


def _sid(ordinal: int) -> str:
    return f"S{ordinal}"


def build_context(db: Session, project: PitchProject, language: str | None = None) -> PitchContext:
    ctx = PitchContext(project_id=project.id, client_name=project.client_name, industry=project.industry or "",
                       persona=project.persona or "", pitch_length=project.pitch_length,
                       language=language or project.output_language)
    src_by_id = {s.id: s for s in project.sources}

    def sids(ids) -> list[str]:
        out = []
        for i in ids or []:
            s = src_by_id.get(uuid.UUID(str(i)))
            if s is not None:
                sid = _sid(s.ordinal)
                ctx.sources.setdefault(sid, {"id": str(s.id), "url": s.url, "title": s.title, "publisher": s.publisher,
                                             "page_age": s.page_age, "retrieved_at": s.retrieved_at.isoformat()})
                out.append(sid)
        return out

    research = project.research or {}
    if research.get("client_overview"):
        ov = research["client_overview"]
        ctx.overview = ov.get("text", "") + "".join(f" [{s}]" for s in sids(ov.get("source_ids")))
    for c in research.get("industry_context", []):
        ctx.industry_context.append(c.get("text", "") + "".join(f" [{s}]" for s in sids(c.get("source_ids"))))

    chunk_pid: dict[str, str] = {}

    def add_passage(chunk_id: str, toolkit_id: uuid.UUID, product: str, label: str, location: dict, text: str) -> str:
        if chunk_id in chunk_pid:
            return chunk_pid[chunk_id]
        pid = f"P{len(chunk_pid) + 1}"
        chunk_pid[chunk_id] = pid
        ctx.passages[pid] = {"chunk_id": chunk_id, "toolkit_id": str(toolkit_id), "product_name": product,
                             "label": label, "location": location, "text": text}
        return pid

    relevant = [p for p in project.problems if p.decision == "relevant"]
    for i, p in enumerate(relevant, start=1):
        products = []
        for m in p.mappings:
            if not m.selected:
                continue
            products.append(m.product_name)
            ctx.products.setdefault(m.product_name, m.toolkit_id)
            for c in m.citations or []:
                chunk = db.get(Chunk, uuid.UUID(c["chunk_id"]))
                text = chunk.text if chunk is not None else c.get("excerpt", "")
                add_passage(c["chunk_id"], m.toolkit_id, m.product_name, c.get("label", ""), c.get("location") or {}, text)
        ctx.problems.append({
            "qid": f"Q{i}", "id": str(p.id), "statement": p.statement, "evidence": p.evidence,
            "persona_relevance": p.persona_relevance, "sids": sids(p.source_ids), "products": list(dict.fromkeys(products)),
            "gap_note": p.gap_note if not products else None,
        })

    # More passages per selected product (roadmap, impact, privacy) so the solution and deck stay grounded.
    for product, toolkit_id in ctx.products.items():
        for h in search(db, f"{product} {EXTRA_QUERY}", k=EXTRA_PASSAGES_PER_PRODUCT,
                        filters=SearchFilters(toolkit_ids=[toolkit_id])):
            add_passage(str(h.chunk_id), h.toolkit_id, h.product_name, h.citation_label(), h.location, h.text)

    ctx.glossary = [{"term_en": g.term_en, "term_id": g.term_id, "keep_as_is": g.keep_as_is}
                    for g in db.scalars(select(GlossaryTerm).order_by(GlossaryTerm.term_en))]
    from app.services.learning import lessons

    rivals = {p.competitor_name for p in project.problems if p.competitor_name}
    rivals |= set(db.scalars(select(PitchProject.outcome_competitor).where(
        PitchProject.client_name_norm == project.client_name_norm, PitchProject.outcome_competitor.is_not(None))))
    ctx.competitor_names = sorted(rivals)
    ctx.lessons = lessons(db, project)
    return ctx


def dumps(obj) -> str:
    return json.dumps(obj, ensure_ascii=False, indent=1)


def toolkit_names(db: Session, ids: list[uuid.UUID]) -> dict[uuid.UUID, str]:
    return {t.id: t.product_name for t in db.scalars(select(Toolkit).where(Toolkit.id.in_(ids)))}


def plain(term: str) -> str:
    return re.sub(r"\s*\(.*?\)\s*", " ", term).strip()

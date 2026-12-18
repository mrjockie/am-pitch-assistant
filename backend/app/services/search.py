"""Hybrid retrieval over the knowledge base: vector similarity + Postgres full-text, merged with
Reciprocal Rank Fusion (RRF).

Why hybrid: vectors capture meaning across Bahasa Indonesia / English; full-text catches exact product
names and acronyms ("SMS Banking", "KYC") that vectors sometimes miss.

Hard filters (always applied): version is current + ready, toolkit not retired, not expired.
Optional filters: product (toolkit ids), industries (overlap), as-of date.
"""
from __future__ import annotations

import re
import uuid
from dataclasses import dataclass
from datetime import date

from sqlalchemy import Select, and_, func, or_, select
from sqlalchemy.orm import Session

from app.models import Chunk, Toolkit, ToolkitVersion, VersionStatus
from app.services.embeddings import get_embedder

RRF_K = 60
# Very common words that would match almost every chunk (Bahasa Indonesia + English).
_STOP = {
    "yang", "dan", "di", "ke", "dari", "untuk", "dengan", "ini", "itu", "atau", "pada", "adalah", "apa", "bagaimana",
    "the", "and", "of", "to", "in", "for", "with", "is", "are", "what", "how", "does", "do", "on", "an", "our", "we",
}


@dataclass
class SearchFilters:
    toolkit_ids: list[uuid.UUID] | None = None
    industries: list[str] | None = None
    as_of: date | None = None


@dataclass
class SearchHit:
    chunk_id: uuid.UUID
    text: str
    location: dict
    toolkit_id: uuid.UUID
    product_name: str
    toolkit_version_id: uuid.UUID
    version_no: int
    filename: str
    score: float
    vector_rank: int | None
    text_rank: int | None

    def citation_label(self) -> str:
        loc = self.location or {}
        kind, num = loc.get("kind"), loc.get("number")
        where = {"page": f"p.{num}", "slide": f"slide {num}", "sheet": f"sheet '{loc.get('sheet')}'"}.get(
            kind, f"section {num}" if num else ""
        )
        title = loc.get("section_title")
        parts = [f"{self.product_name} v{self.version_no}", self.filename, where]
        if title and kind != "sheet":
            parts.append(f"“{title[:60]}”")
        return " · ".join(p for p in parts if p)


def _base_query(filters: SearchFilters) -> Select:
    today = filters.as_of or date.today()
    conds = [
        ToolkitVersion.is_current.is_(True),
        ToolkitVersion.status == VersionStatus.ready,
        Toolkit.retired.is_(False),
        or_(ToolkitVersion.valid_until.is_(None), ToolkitVersion.valid_until >= today),
    ]
    if filters.toolkit_ids:
        conds.append(Toolkit.id.in_(filters.toolkit_ids))
    if filters.industries:
        conds.append(Toolkit.industries.overlap(filters.industries))
    return (
        select(Chunk.id)
        .join(ToolkitVersion, Chunk.toolkit_version_id == ToolkitVersion.id)
        .join(Toolkit, ToolkitVersion.toolkit_id == Toolkit.id)
        .where(and_(*conds))
    )


def search(db: Session, query: str, k: int = 8, filters: SearchFilters | None = None, candidates: int = 40) -> list[SearchHit]:
    query = query.strip()
    if not query:
        return []
    filters = filters or SearchFilters()

    # 1) vector ranking
    qvec = get_embedder().embed([query])[0]
    distance = Chunk.embedding.cosine_distance(qvec)
    vec_ids = db.execute(_base_query(filters).order_by(distance).limit(candidates)).scalars().all()

    # 2) full-text ranking ('simple' config: works for both Bahasa Indonesia and English, no stemming).
    #    Tokens are OR-ed so partial matches still rank; ts_rank_cd rewards chunks matching more tokens.
    tokens = [t for t in re.findall(r"[a-z0-9]+", query.lower()) if len(t) > 1 and t not in _STOP]
    text_ids: list[uuid.UUID] = []
    if tokens:
        tsq = func.to_tsquery("simple", " | ".join(dict.fromkeys(tokens)))
        text_q = (
            _base_query(filters)
            .where(Chunk.tsv.op("@@")(tsq))
            .order_by(func.ts_rank_cd(Chunk.tsv, tsq).desc())
            .limit(candidates)
        )
        text_ids = list(db.execute(text_q).scalars().all())

    # 3) reciprocal rank fusion
    scores: dict[uuid.UUID, float] = {}
    vrank = {cid: i + 1 for i, cid in enumerate(vec_ids)}
    trank = {cid: i + 1 for i, cid in enumerate(text_ids)}
    for cid, r in vrank.items():
        scores[cid] = scores.get(cid, 0.0) + 1.0 / (RRF_K + r)
    for cid, r in trank.items():
        scores[cid] = scores.get(cid, 0.0) + 1.0 / (RRF_K + r)
    top = sorted(scores, key=scores.get, reverse=True)[:k]
    if not top:
        return []

    rows = db.execute(
        select(Chunk, ToolkitVersion, Toolkit)
        .join(ToolkitVersion, Chunk.toolkit_version_id == ToolkitVersion.id)
        .join(Toolkit, ToolkitVersion.toolkit_id == Toolkit.id)
        .where(Chunk.id.in_(top))
    ).all()
    by_id = {c.id: (c, v, t) for c, v, t in rows}
    hits = []
    for cid in top:
        c, v, t = by_id[cid]
        hits.append(
            SearchHit(
                chunk_id=c.id, text=c.text, location=c.location, toolkit_id=t.id, product_name=t.product_name,
                toolkit_version_id=v.id, version_no=v.version_no, filename=v.filename, score=round(scores[cid], 5),
                vector_rank=vrank.get(cid), text_rank=trank.get(cid),
            )
        )
    return hits

"""Glossary helpers.

`expand_query` adds the other language's term for every glossary term found in a search query, so an
English problem statement can still find passages in a Bahasa Indonesia toolkit (and the reverse). The
production embedding model (bge-m3) is multilingual, but full-text search and the offline hash embedder
are not, so this keeps hybrid retrieval useful across languages.
"""
from __future__ import annotations

import re

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import GlossaryTerm


def _plain(term: str) -> str:
    return re.sub(r"\s*\(.*?\)\s*", " ", term).strip().lower()


def _contains(text: str, term: str) -> bool:
    return bool(term) and re.search(rf"(?<![a-z0-9]){re.escape(term)}", text) is not None


def expand_query(db: Session, query: str) -> str:
    extra = translations(db, query)
    return query if not extra else f"{query} ({'; '.join(extra)})"


def translations(db: Session, query: str) -> list[str]:
    """Other-language equivalents of the glossary terms found in `query`."""
    low = query.lower()
    extra: list[str] = []
    for t in db.scalars(select(GlossaryTerm)):
        en, id_ = _plain(t.term_en), _plain(t.term_id)
        if not en or not id_ or en == id_:
            continue
        if _contains(low, en) and not _contains(low, id_):
            extra.append(id_)
        elif _contains(low, id_) and not _contains(low, en):
            extra.append(en)
    return list(dict.fromkeys(extra))

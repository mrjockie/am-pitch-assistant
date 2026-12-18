from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.db import get_db
from app.models import User
from app.schemas import AskOut, HitOut, SearchIn
from app.security import require_any
from app.services.llm.client import LLMError
from app.services.qa import ask
from app.services.search import SearchFilters, SearchHit, search
from app.services.usage import track_now

router = APIRouter(prefix="/api/kb", tags=["knowledge base"])


def _hit(h: SearchHit) -> HitOut:
    return HitOut(
        chunk_id=h.chunk_id, text=h.text, location=h.location, toolkit_id=h.toolkit_id, product_name=h.product_name,
        toolkit_version_id=h.toolkit_version_id, version_no=h.version_no, filename=h.filename, score=h.score,
        vector_rank=h.vector_rank, text_rank=h.text_rank, citation=h.citation_label(),
    )


def _filters(body: SearchIn) -> SearchFilters:
    return SearchFilters(toolkit_ids=body.toolkit_ids or None, industries=body.industries or None)


@router.post("/search", response_model=list[HitOut])
def kb_search(body: SearchIn, db: Session = Depends(get_db), _: User = Depends(require_any)):
    return [_hit(h) for h in search(db, body.query, k=body.k, filters=_filters(body))]


@router.post("/ask", response_model=AskOut)
def kb_ask(body: SearchIn, db: Session = Depends(get_db), user: User = Depends(require_any)):
    try:
        r = ask(db, body.query, filters=_filters(body), k=body.k, user_id=user.id)
    except LLMError as e:
        raise HTTPException(502, f"The language model could not answer: {e}")
    except Exception as e:
        # e.g. missing API key or network problem: surface a readable error instead of a 500
        if type(e).__module__.startswith("anthropic"):
            raise HTTPException(502, f"Claude API error: {type(e).__name__}. Check ANTHROPIC_API_KEY and network access.")
        raise
    track_now(db, user.id, "kb_question", answered=r.answer_found)
    return AskOut(
        answer_found=r.answer_found, answer=r.answer, citations=[_hit(h) for h in r.citations],
        passages=[_hit(h) for h in r.passages], dropped_citations=r.dropped_citations,
    )

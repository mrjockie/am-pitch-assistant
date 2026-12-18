"""Jobs, LLM audit log, and system info."""
import uuid

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import get_db
from app.models import Job, LLMCall, Role, User
from app.schemas import JobOut, LLMCallDetail, LLMCallOut
from app.security import require_admin, require_any
from app.services.ingest.thumbnails import soffice_binary
from app.services.llm.prompts import list_prompts

router = APIRouter(prefix="/api", tags=["admin"])


@router.get("/health")
def health():
    return {"status": "ok"}


@router.get("/jobs/{job_id}", response_model=JobOut)
def get_job(job_id: uuid.UUID, db: Session = Depends(get_db), user: User = Depends(require_any)):
    job = db.get(Job, job_id)
    if job is None or (user.role != Role.admin and job.created_by != user.id):
        raise HTTPException(404, "Job not found")
    return job


@router.get("/jobs", response_model=list[JobOut])
def list_jobs(limit: int = Query(50, le=200), db: Session = Depends(get_db), _: User = Depends(require_admin)):
    return db.scalars(select(Job).order_by(Job.created_at.desc()).limit(limit)).all()


@router.get("/llm-calls", response_model=list[LLMCallOut])
def list_llm_calls(
    limit: int = Query(100, le=500), prompt_name: str | None = None, project_id: uuid.UUID | None = None,
    db: Session = Depends(get_db), _: User = Depends(require_admin),
):
    q = select(LLMCall).order_by(LLMCall.created_at.desc()).limit(limit)
    if prompt_name:
        q = q.where(LLMCall.prompt_name == prompt_name)
    if project_id:
        q = q.where(LLMCall.project_id == project_id)
    return db.scalars(q).all()


@router.get("/llm-calls/{call_id}", response_model=LLMCallDetail)
def get_llm_call(call_id: uuid.UUID, db: Session = Depends(get_db), _: User = Depends(require_admin)):
    c = db.get(LLMCall, call_id)
    if c is None:
        raise HTTPException(404, "Not found")
    return c


@router.get("/system")
def system_info(_: User = Depends(require_admin)):
    s = get_settings()
    return {
        "llm_provider": s.llm_provider,
        "llm_model_strong": s.llm_model_strong,
        "llm_model_fast": s.llm_model_fast,
        "embeddings_provider": s.embeddings_provider,
        "embeddings_url": s.embeddings_url if s.embeddings_provider == "tei" else None,
        "libreoffice": bool(soffice_binary()),
        "prompts": [{"name": p.name, "version": p.version, "tier": p.tier, "description": p.description} for p in list_prompts()],
    }

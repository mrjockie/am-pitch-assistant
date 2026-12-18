"""Postgres-backed job queue: no Redis needed.

Workers claim jobs with SELECT ... FOR UPDATE SKIP LOCKED, so several workers can run safely.
Handlers report progress, which the UI polls through /api/jobs/{id}.
"""
from __future__ import annotations

import logging
import traceback
import uuid
from datetime import datetime, timedelta, timezone
from typing import Callable

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.db import SessionLocal
from app.models import Job, JobStatus

log = logging.getLogger(__name__)

Handler = Callable[["JobContext"], None]
HANDLERS: dict[str, Handler] = {}
STALE_AFTER = timedelta(minutes=30)


def handler(job_type: str):
    def deco(fn: Handler) -> Handler:
        HANDLERS[job_type] = fn
        return fn

    return deco


class JobContext:
    def __init__(self, job_id: uuid.UUID, payload: dict):
        self.job_id = job_id
        self.payload = payload

    def progress(self, fraction: float, message: str | None = None) -> None:
        with SessionLocal() as db:
            db.execute(
                update(Job).where(Job.id == self.job_id).values(progress=max(0.0, min(1.0, fraction)), message=message)
            )
            db.commit()


def enqueue(db: Session, job_type: str, payload: dict, created_by: uuid.UUID | None = None,
            project_id: uuid.UUID | None = None) -> Job:
    if job_type not in HANDLERS:
        raise ValueError(f"No handler registered for job type '{job_type}'")
    job = Job(type=job_type, payload=payload, created_by=created_by, project_id=project_id, message="Queued")
    db.add(job)
    db.flush()
    return job


def claim_next(db: Session) -> Job | None:
    """Claim the oldest queued job (or a 'running' job whose worker died long ago)."""
    stale = datetime.now(timezone.utc) - STALE_AFTER
    job = db.execute(
        select(Job)
        .where((Job.status == JobStatus.queued) | ((Job.status == JobStatus.running) & (Job.started_at < stale)))
        .order_by(Job.created_at)
        .limit(1)
        .with_for_update(skip_locked=True)
    ).scalar_one_or_none()
    if job is None:
        return None
    job.status = JobStatus.running
    job.started_at = datetime.now(timezone.utc)
    job.attempts += 1
    job.message = "Started"
    db.commit()
    return job


def run_job(job_id: uuid.UUID) -> JobStatus:
    with SessionLocal() as db:
        job = db.get(Job, job_id)
        assert job is not None
        job_type, payload = job.type, dict(job.payload)
    fn = HANDLERS.get(job_type)
    try:
        if fn is None:
            raise RuntimeError(f"Unknown job type '{job_type}'")
        fn(JobContext(job_id, payload))
    except Exception as e:  # handler failures are recorded on the job, never crash the worker
        log.exception("Job %s (%s) failed", job_id, job_type)
        with SessionLocal() as db:
            db.execute(
                update(Job).where(Job.id == job_id).values(
                    status=JobStatus.failed, error=f"{type(e).__name__}: {e}\n{traceback.format_exc()[-2000:]}",
                    message="Failed", finished_at=datetime.now(timezone.utc),
                )
            )
            db.commit()
        return JobStatus.failed
    with SessionLocal() as db:
        db.execute(
            update(Job).where(Job.id == job_id).values(
                status=JobStatus.succeeded, progress=1.0, message="Done", finished_at=datetime.now(timezone.utc)
            )
        )
        db.commit()
    return JobStatus.succeeded


def run_pending(max_jobs: int = 100) -> int:
    """Process queued jobs synchronously (used by tests and the seed script)."""
    n = 0
    while n < max_jobs:
        with SessionLocal() as db:
            job = claim_next(db)
            if job is None:
                return n
            job_id = job.id
        run_job(job_id)
        n += 1
    return n

"""Opportunity radar: saved searches, signals, convert to a pitch project; in-app notifications (Phase 4)."""
import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.api.projects import _detail, _start_research
from app.db import get_db
from app.models import Job, Notification, PitchProject, ProjectStatus as S, RadarSearch, RadarSignal, Role, User
from app.schemas import (
    JobOut,
    NotificationOut,
    NotificationsRead,
    ProjectDetail,
    RadarSearchIn,
    RadarSearchOut,
    RadarSearchUpdate,
    RadarSignalOut,
    SignalConvertIn,
    SignalUpdate,
)
from app.security import require_any
from app.services.llm.schemas import SIGNAL_TYPES
from app.services.projects import workflow as wf
from app.services.usage import track
from app.services.radar.run import RADAR_JOB, enqueue_run, next_run

router = APIRouter(prefix="/api/radar", tags=["radar"])
notifications_router = APIRouter(prefix="/api/notifications", tags=["notifications"])


# ------------------------------------------------------------------ helpers
def _load(db: Session, search_id: uuid.UUID, user: User, write: bool = False) -> RadarSearch:
    """Same rule as projects: AMs see their own searches, managers/admins read all, owner (or admin) writes."""
    s = db.get(RadarSearch, search_id)
    if s is None or (s.owner_id != user.id and user.role == Role.am):
        raise HTTPException(404, "Radar search not found")
    if write and not (s.owner_id == user.id or user.role == Role.admin):
        raise HTTPException(403, "Only the owner can change this search")
    return s


def _signal(db: Session, signal_id: uuid.UUID, user: User, write: bool = False) -> tuple[RadarSignal, RadarSearch]:
    sig = db.get(RadarSignal, signal_id)
    if sig is None:
        raise HTTPException(404, "Signal not found")
    try:
        s = _load(db, sig.search_id, user, write)
    except HTTPException as e:
        raise HTTPException(e.status_code, "Signal not found" if e.status_code == 404 else e.detail)
    return sig, s


def _latest_job(db: Session, search_id: uuid.UUID) -> Job | None:
    return db.scalar(select(Job).where(Job.type == RADAR_JOB, Job.payload["search_id"].astext == str(search_id))
                     .order_by(Job.created_at.desc()).limit(1))


def _out(db: Session, s: RadarSearch, user: User, with_job: bool = True) -> RadarSearchOut:
    total, new, top = db.execute(select(
        func.count(RadarSignal.id), func.count(RadarSignal.id).filter(RadarSignal.status == "new"), func.max(RadarSignal.score),
    ).where(RadarSignal.search_id == s.id, RadarSignal.status != "dismissed")).one()
    owner = db.get(User, s.owner_id)
    job = _latest_job(db, s.id) if with_job else None
    return RadarSearchOut.model_validate(s).model_copy(update={
        "owner_name": owner.name if owner else None, "signal_count": total, "new_count": new, "top_score": top,
        "can_edit": s.owner_id == user.id or user.role == Role.admin,
        "job": JobOut.model_validate(job) if job else None,
    })


def _clean_types(types: list[str]) -> list[str]:
    bad = [t for t in types if t not in SIGNAL_TYPES]
    if bad:
        raise HTTPException(422, f"Unknown signal type(s): {', '.join(bad)}")
    return list(dict.fromkeys(types))


def _check_target(mode: str, client_name: str | None, keywords: str | None, industry: str | None) -> None:
    if mode == "client" and not (client_name or "").strip():
        raise HTTPException(422, "A client search needs a client name")
    if mode == "discovery" and not ((keywords or "").strip() or (industry or "").strip()):
        raise HTTPException(422, "A discovery search needs keywords or an industry")


# ------------------------------------------------------------------ searches
@router.get("/searches", response_model=list[RadarSearchOut])
def list_searches(mine: bool = False, db: Session = Depends(get_db), user: User = Depends(require_any)):
    q = select(RadarSearch).order_by(RadarSearch.created_at.desc())
    if user.role == Role.am or mine:
        q = q.where(RadarSearch.owner_id == user.id)
    return [_out(db, s, user) for s in db.scalars(q)]


@router.post("/searches", response_model=RadarSearchOut, status_code=201)
def create_search(body: RadarSearchIn, db: Session = Depends(get_db), user: User = Depends(require_any)):
    _check_target(body.mode, body.client_name, body.keywords, body.industry)
    client = (body.client_name or "").strip() or None if body.mode == "client" else None
    name = (body.name or "").strip() or (f"Watch: {client}" if client else
                                         "Discover: " + ", ".join(x for x in [body.keywords, body.industry] if x)[:200])
    now = datetime.now(timezone.utc)
    s = RadarSearch(
        owner_id=user.id, name=name[:255], mode=body.mode, client_name=client,
        keywords=(body.keywords or "").strip() or None, industry=(body.industry or "").strip() or None,
        signal_types=_clean_types(body.signal_types), schedule=body.schedule, alert_min_score=body.alert_min_score,
        next_run_at=next_run(body.schedule, now),
    )
    db.add(s)
    db.flush()
    track(db, user.id, "radar_search_created", mode=s.mode)
    if body.run_now:
        enqueue_run(db, s, user.id)
    db.commit()
    return _out(db, s, user)


@router.get("/searches/{search_id}", response_model=RadarSearchOut)
def get_search(search_id: uuid.UUID, db: Session = Depends(get_db), user: User = Depends(require_any)):
    return _out(db, _load(db, search_id, user), user)


@router.patch("/searches/{search_id}", response_model=RadarSearchOut)
def update_search(search_id: uuid.UUID, body: RadarSearchUpdate, db: Session = Depends(get_db),
                  user: User = Depends(require_any)):
    s = _load(db, search_id, user, write=True)
    data = body.model_dump(exclude_unset=True)
    if "signal_types" in data and data["signal_types"] is not None:
        data["signal_types"] = _clean_types(data["signal_types"])
    for k, v in data.items():
        if v is None and k in ("name", "signal_types", "schedule", "alert_min_score"):
            continue
        setattr(s, k, v.strip() or None if isinstance(v, str) and k not in ("schedule",) else v)
    _check_target(s.mode, s.client_name, s.keywords, s.industry)
    if not s.name:
        raise HTTPException(422, "Name is required")
    if "schedule" in data:
        s.next_run_at = next_run(s.schedule, datetime.now(timezone.utc))
    db.commit()
    return _out(db, s, user)


@router.delete("/searches/{search_id}", status_code=204)
def delete_search(search_id: uuid.UUID, db: Session = Depends(get_db), user: User = Depends(require_any)):
    s = _load(db, search_id, user, write=True)
    db.delete(s)
    db.commit()
    return Response(status_code=204)


@router.post("/searches/{search_id}/run", response_model=RadarSearchOut, status_code=202)
def run_search_now(search_id: uuid.UUID, db: Session = Depends(get_db), user: User = Depends(require_any)):
    s = _load(db, search_id, user, write=True)
    enqueue_run(db, s, user.id)
    track(db, user.id, "radar_run")
    db.commit()
    return _out(db, s, user)


# ------------------------------------------------------------------ signals
@router.get("/searches/{search_id}/signals", response_model=list[RadarSignalOut])
def list_signals(search_id: uuid.UUID, status: str | None = None, min_score: int = 0,
                 db: Session = Depends(get_db), user: User = Depends(require_any)):
    """Default: everything except dismissed, best first. status=all|new|saved|dismissed|converted filters."""
    s = _load(db, search_id, user)
    q = select(RadarSignal).where(RadarSignal.search_id == s.id, RadarSignal.score >= min_score)
    if status in (None, ""):
        q = q.where(RadarSignal.status != "dismissed")
    elif status != "all":
        q = q.where(RadarSignal.status == status)
    return list(db.scalars(q.order_by(RadarSignal.score.desc(), RadarSignal.created_at.desc())))


@router.patch("/signals/{signal_id}", response_model=RadarSignalOut)
def update_signal(signal_id: uuid.UUID, body: SignalUpdate, db: Session = Depends(get_db),
                  user: User = Depends(require_any)):
    sig, _ = _signal(db, signal_id, user, write=True)
    if sig.status == "converted":
        raise HTTPException(409, "This signal is already a pitch project")
    sig.status = body.status
    db.commit()
    return sig


@router.post("/signals/{signal_id}/convert", response_model=ProjectDetail, status_code=201)
def convert_signal(signal_id: uuid.UUID, body: SignalConvertIn, db: Session = Depends(get_db),
                   user: User = Depends(require_any)):
    """Start a pitch project from a signal. The signal becomes meeting context; research then runs as usual."""
    sig, s = _signal(db, signal_id, user, write=True)
    if sig.status == "converted" and sig.project_id:
        raise HTTPException(409, "This signal is already a pitch project")
    client = (body.client_name or sig.organization or "").strip()
    if len(client) < 2:
        raise HTTPException(422, "The signal names no organisation; enter the client name")
    notes = (f"From opportunity radar ({sig.signal_type}, retrieved {sig.retrieved_at:%Y-%m-%d}): {sig.title}\n"
             f"{sig.summary or ''}\nSource: {sig.url}").strip()
    project = PitchProject(
        owner_id=user.id, client_name=client[:255], client_name_norm=wf.normalize_client_name(client),
        industry=s.industry, persona=(body.persona or "").strip() or None, meeting_notes=notes,
        output_language="id", pitch_length=30, status=S.draft.value,
    )
    db.add(project)
    db.flush()
    sig.status, sig.project_id = "converted", project.id
    track(db, user.id, "signal_converted", project.id, signal_type=sig.signal_type)
    if body.start_research:
        db.refresh(project)
        _start_research(db, project, user)
    db.commit()
    return _detail(db, project, user)


# ------------------------------------------------------------------ notifications
@notifications_router.get("", response_model=list[NotificationOut])
def list_notifications(unread: bool = False, limit: int = 30, db: Session = Depends(get_db),
                       user: User = Depends(require_any)):
    q = select(Notification).where(Notification.user_id == user.id)
    if unread:
        q = q.where(Notification.read_at.is_(None))
    return list(db.scalars(q.order_by(Notification.created_at.desc()).limit(max(1, min(limit, 100)))))


@notifications_router.get("/unread-count")
def unread_count(db: Session = Depends(get_db), user: User = Depends(require_any)) -> dict:
    n = db.scalar(select(func.count(Notification.id)).where(Notification.user_id == user.id, Notification.read_at.is_(None)))
    return {"count": n or 0}


@notifications_router.post("/read")
def mark_read(body: NotificationsRead, db: Session = Depends(get_db), user: User = Depends(require_any)) -> dict:
    q = update(Notification).where(Notification.user_id == user.id, Notification.read_at.is_(None))
    if body.ids:
        q = q.where(Notification.id.in_(body.ids))
    res = db.execute(q.values(read_at=datetime.now(timezone.utc)))
    db.commit()
    return {"updated": res.rowcount}

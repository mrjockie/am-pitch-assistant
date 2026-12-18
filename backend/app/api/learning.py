"""Phase 5: win/loss outcome and output ratings on projects; dashboard analytics; prompt quality."""
import csv
import io
import uuid

from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.projects import _detail, _load
from app.db import get_db
from app.models import OutputFeedback, PitchDraft, Role, User
from app.schemas import FeedbackIn, FeedbackOut, OutcomeIn, ProjectDetail
from app.security import require_admin, require_any
from app.services import analytics
from app.services.learning import OUTCOME_REASONS, OutcomeError, TARGET_PROMPTS, set_outcome
from app.services.usage import track

router = APIRouter(tags=["learning & management"])


# ------------------------------------------------------------------ outcome (win/loss)
@router.put("/api/projects/{project_id}/outcome", response_model=ProjectDetail)
def put_outcome(project_id: uuid.UUID, body: OutcomeIn, db: Session = Depends(get_db), user: User = Depends(require_any)):
    project = _load(db, project_id, user, write=True)
    try:
        set_outcome(project, body.outcome, reason=body.reason, note=body.note, competitor=body.competitor,
                    deal_value_idr=body.deal_value_idr, pitched_at=body.pitched_at)
    except OutcomeError as e:
        raise HTTPException(422, str(e))
    track(db, user.id, "outcome_set", project.id, outcome=body.outcome)
    db.commit()
    return _detail(db, project, user)


@router.get("/api/outcome-reasons")
def outcome_reasons(_: User = Depends(require_any)) -> list[dict]:
    return [{"value": k, "label": v} for k, v in OUTCOME_REASONS.items()]


# ------------------------------------------------------------------ output ratings
@router.post("/api/projects/{project_id}/feedback", response_model=FeedbackOut, status_code=201)
def give_feedback(project_id: uuid.UUID, body: FeedbackIn, db: Session = Depends(get_db), user: User = Depends(require_any)):
    """Rate an output. The prompt versions that produced it are copied, so ratings can be reviewed per version."""
    project = _load(db, project_id, user)
    if body.rating not in (1, -1):
        raise HTTPException(422, "Rating must be 1 (useful) or -1 (not useful)")
    names = TARGET_PROMPTS[body.target]
    draft = None
    if body.target == "research":
        if not project.research:
            raise HTTPException(409, "There is no research to rate yet")
        versions = project.research.get("prompt_versions") or {}
    else:
        if body.draft_id:
            draft = db.get(PitchDraft, body.draft_id)
        else:
            draft = db.scalar(select(PitchDraft).where(PitchDraft.project_id == project.id)
                              .order_by(PitchDraft.version_no.desc()).limit(1))
        if draft is None or draft.project_id != project.id:
            raise HTTPException(409, "There is no pitch draft to rate yet")
        versions = draft.prompt_versions or {}
    fb = OutputFeedback(project_id=project.id, draft_id=draft.id if draft else None, target=body.target,
                        rating=body.rating, comment=(body.comment or "").strip() or None,
                        prompt_versions={n: versions[n] for n in names if n in versions}, user_id=user.id)
    db.add(fb)
    track(db, user.id, "feedback_given", project.id, target=body.target, rating=body.rating)
    db.commit()
    return fb


@router.get("/api/projects/{project_id}/feedback", response_model=list[FeedbackOut])
def list_feedback(project_id: uuid.UUID, db: Session = Depends(get_db), user: User = Depends(require_any)):
    project = _load(db, project_id, user)
    return list(db.scalars(select(OutputFeedback).where(OutputFeedback.project_id == project.id)
                           .order_by(OutputFeedback.created_at.desc())))


# ------------------------------------------------------------------ analytics
def _scope(user: User, owner_id: uuid.UUID | None) -> uuid.UUID | None:
    """AMs always see only their own figures; managers and admins see everyone or one AM."""
    return user.id if user.role == Role.am else owner_id


@router.get("/api/analytics/overview")
def get_overview(days: int = 90, owner_id: uuid.UUID | None = None, db: Session = Depends(get_db),
                 user: User = Depends(require_any)) -> dict:
    if not 7 <= days <= 730:
        raise HTTPException(422, "days must be between 7 and 730")
    out = analytics.overview(db, days, _scope(user, owner_id))
    if user.role != Role.am:
        out["owners"] = [{"id": str(u.id), "name": u.name} for u in
                         db.scalars(select(User).where(User.role == Role.am).order_by(User.name))]
    return out


@router.get("/api/analytics/projects.csv")
def export_projects(days: int = 365, owner_id: uuid.UUID | None = None, db: Session = Depends(get_db),
                    user: User = Depends(require_any)) -> Response:
    rows = analytics.project_rows(db, max(7, min(days, 730)), _scope(user, owner_id))
    buf = io.StringIO()
    cols = ["created", "owner", "client", "industry", "persona", "status", "outcome", "reason", "deal_value_idr",
            "pitched_at", "products"]
    w = csv.DictWriter(buf, fieldnames=cols)
    w.writeheader()
    for r in rows:
        # neutralise spreadsheet formulas in free text (CSV injection)
        w.writerow({k: ("'" + v if isinstance(v, str) and v[:1] in "=+-@" else v) for k, v in r.items()})
    return Response(buf.getvalue(), media_type="text/csv",
                    headers={"Content-Disposition": 'attachment; filename="pitch-projects.csv"'})


@router.get("/api/analytics/prompts")
def get_prompt_quality(days: int = 180, db: Session = Depends(get_db), _: User = Depends(require_admin)) -> list[dict]:
    return analytics.prompt_quality(db, max(7, min(days, 730)))

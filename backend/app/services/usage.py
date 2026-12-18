"""Usage analytics (Phase 5): one row per meaningful action. Ids and small enum values only, never content."""
from __future__ import annotations

import uuid

from sqlalchemy.orm import Session

from app.models import UsageEvent

EVENTS = {
    "login", "kb_question", "project_created", "research_started", "project_confirmed", "pitch_generated",
    "slide_regenerated", "slide_edited", "script_regenerated", "pitch_translated", "pitch_downloaded",
    "radar_search_created", "radar_run", "signal_converted", "outcome_set", "feedback_given",
}


def _safe(v):
    if isinstance(v, bool) or isinstance(v, int):
        return v
    return str(v)[:32]


def track(db: Session, user_id: uuid.UUID | None, event: str, project_id: uuid.UUID | None = None, **meta) -> None:
    """Add an event to the session (the caller commits). Unknown events are a programming error."""
    if event not in EVENTS:
        raise ValueError(f"Unknown usage event '{event}'")
    db.add(UsageEvent(user_id=user_id, event=event, project_id=project_id, meta={k: _safe(v) for k, v in meta.items()}))


def track_now(db: Session, user_id: uuid.UUID | None, event: str, project_id: uuid.UUID | None = None, **meta) -> None:
    """Track and commit at once (for endpoints that already committed their own work)."""
    track(db, user_id, event, project_id, **meta)
    db.commit()

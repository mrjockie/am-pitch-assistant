"""Project version history: a JSON snapshot of the whole project after each important step."""
from __future__ import annotations

import uuid

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import PitchProject, ProblemStatement, ProjectSnapshot, SolutionMapping
from app.services.projects.workflow import require_editable

_PROBLEM_FIELDS = ["statement", "original_statement", "evidence", "category", "persona_relevance", "confidence",
                   "origin", "decision", "served_by", "competitor_name", "decision_reason", "rank",
                   "mapping_status", "gap_note"]
_MAPPING_FIELDS = ["product_name", "rationale", "fit", "citations", "origin", "selected"]


def serialize(project: PitchProject) -> dict:
    return {
        "project": {
            "client_name": project.client_name, "industry": project.industry, "persona": project.persona,
            "meeting_notes": project.meeting_notes, "output_language": project.output_language,
            "pitch_length": project.pitch_length, "status": project.status, "research": project.research,
        },
        "problems": [
            {
                "id": str(p.id), **{f: getattr(p, f) for f in _PROBLEM_FIELDS},
                "source_ids": [str(s) for s in (p.source_ids or [])],
                "mappings": [{"toolkit_id": str(m.toolkit_id), **{f: getattr(m, f) for f in _MAPPING_FIELDS}}
                             for m in p.mappings],
            }
            for p in project.problems
        ],
    }


def take_snapshot(db: Session, project: PitchProject, reason: str, user_id: uuid.UUID | None = None) -> ProjectSnapshot:
    db.flush()
    db.refresh(project)
    last = db.scalar(select(func.max(ProjectSnapshot.version_no)).where(ProjectSnapshot.project_id == project.id)) or 0
    snap = ProjectSnapshot(project_id=project.id, version_no=last + 1, reason=reason, state=serialize(project),
                           created_by=user_id)
    db.add(snap)
    db.flush()
    return snap


def restore_snapshot(db: Session, project: PitchProject, snap: ProjectSnapshot) -> None:
    """Bring back the problems, decisions and mappings of an earlier version (sources are never deleted,
    so their ids stay valid). Project settings such as persona are not changed."""
    require_editable(project)
    for p in list(project.problems):
        db.delete(p)
    db.flush()
    for pd in snap.state.get("problems", []):
        p = ProblemStatement(project_id=project.id, **{f: pd.get(f) for f in _PROBLEM_FIELDS},
                             source_ids=[uuid.UUID(s) for s in pd.get("source_ids", [])])
        if p.mapping_status == "mapping":
            p.mapping_status = "failed"
        db.add(p)
        db.flush()
        for md in pd.get("mappings", []):
            db.add(SolutionMapping(problem_id=p.id, toolkit_id=uuid.UUID(md["toolkit_id"]),
                                   **{f: md.get(f) for f in _MAPPING_FIELDS}))
    research = snap.state.get("project", {}).get("research")
    if research is not None:
        project.research = research
    db.flush()
    db.expire(project, ["problems"])

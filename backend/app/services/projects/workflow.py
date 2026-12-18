"""Pitch project state machine and confirmation rules.

    draft ──► researching ──► awaiting_confirmation ──► confirmed
                  │  ▲              │        ▲              │
                  ▼  │              └► researching (re-run)  │
            research_failed                  └──── reopen ◄──┘

Every status change goes through `transition()` so illegal moves fail loudly and are tested in one place.
"""
from __future__ import annotations

import re
import uuid
from datetime import datetime, timezone

from sqlalchemy import delete
from sqlalchemy.orm import Session

from app.models import ClientFeedback, PitchProject, ProblemStatement, ProjectStatus as S

TRANSITIONS: dict[S, set[S]] = {
    S.draft: {S.researching},
    S.researching: {S.awaiting_confirmation, S.research_failed},
    S.research_failed: {S.researching},
    S.awaiting_confirmation: {S.researching, S.confirmed},
    S.confirmed: {S.awaiting_confirmation},
}

DECISIONS = {"pending", "relevant", "served", "not_relevant"}
SERVED_BY = {"telkomsel", "competitor"}


class WorkflowError(ValueError):
    """An action that is not allowed in the project's current state. The API returns it as HTTP 409."""


def normalize_client_name(name: str) -> str:
    """'PT. Maju Bersama Finance Tbk' -> 'maju bersama finance' (used to match feedback across projects)."""
    n = re.sub(r"[^a-z0-9 ]+", " ", name.lower())
    n = re.sub(r"\s+", " ", n).strip()
    n = re.sub(r"^(pt|cv|pd|perum|persero)\s+", "", n)
    while (m := re.sub(r"\s+(tbk|persero)$", "", n)) != n:
        n = m
    return n.strip()


def can_transition(current: str, target: str) -> bool:
    return S(target) in TRANSITIONS.get(S(current), set())


def transition(project: PitchProject, target: S) -> None:
    if not can_transition(project.status, target):
        raise WorkflowError(f"Cannot move a project from '{project.status}' to '{target.value}'")
    project.status = target.value


def require_editable(project: PitchProject) -> None:
    """Problems and mappings can only be changed while the AM is reviewing them."""
    if project.status != S.awaiting_confirmation.value:
        raise WorkflowError(
            "This project cannot be edited now. "
            + ("Reopen it first." if project.status == S.confirmed.value else f"Its status is '{project.status}'.")
        )


def apply_decision(problem: ProblemStatement, decision: str, served_by: str | None = None,
                   competitor_name: str | None = None, reason: str | None = None) -> None:
    """Record the AM's decision. 'served' needs who serves it; 'competitor' needs a competitor name."""
    if decision not in DECISIONS:
        raise WorkflowError(f"Unknown decision '{decision}'")
    served_by = (served_by or "").strip() or None
    competitor_name = (competitor_name or "").strip() or None
    reason = (reason or "").strip() or None
    if decision == "served":
        if served_by not in SERVED_BY:
            raise WorkflowError("Choose who already serves this need: Telkomsel or a competitor")
        if served_by == "competitor" and not competitor_name:
            raise WorkflowError("Enter the competitor's name")
        if served_by == "telkomsel":
            competitor_name = None
    else:
        served_by = competitor_name = None
    if decision == "pending":
        reason = None
    problem.decision = decision
    problem.served_by = served_by
    problem.competitor_name = competitor_name
    problem.decision_reason = reason


def confirmation_blockers(project: PitchProject) -> list[str]:
    """Reasons the AM cannot confirm yet (empty list = ready)."""
    blockers: list[str] = []
    problems = list(project.problems)
    if not problems:
        return ["There are no problem statements."]
    pending = [p for p in problems if p.decision == "pending"]
    if pending:
        blockers.append(f"{len(pending)} problem statement(s) still need a decision.")
    relevant = [p for p in problems if p.decision == "relevant"]
    if not relevant:
        blockers.append("Mark at least one problem as relevant.")
    busy = [p for p in relevant if p.mapping_status == "mapping"]
    if busy:
        blockers.append("Product mapping is still running for some problems.")
    return blockers


def write_feedback(db: Session, project: PitchProject, user_id: uuid.UUID | None) -> int:
    """Store 'already served' and 'not relevant' decisions so later research on this client
    (and, for 'not relevant', this industry) can avoid them. Replaces earlier rows from the same project."""
    db.execute(delete(ClientFeedback).where(ClientFeedback.project_id == project.id))
    n = 0
    for p in project.problems:
        if p.decision not in ("served", "not_relevant"):
            continue
        db.add(ClientFeedback(
            project_id=project.id, user_id=user_id, client_name_norm=project.client_name_norm,
            industry=project.industry, statement=p.statement, decision=p.decision, served_by=p.served_by,
            competitor_name=p.competitor_name, reason=p.decision_reason,
        ))
        n += 1
    return n


def confirm(db: Session, project: PitchProject, user_id: uuid.UUID | None) -> None:
    blockers = confirmation_blockers(project)
    if blockers:
        raise WorkflowError(" ".join(blockers))
    transition(project, S.confirmed)
    project.confirmed_at = datetime.now(timezone.utc)
    write_feedback(db, project, user_id)


def reopen(project: PitchProject) -> None:
    transition(project, S.awaiting_confirmation)
    project.confirmed_at = None


def renumber(problems: list[ProblemStatement]) -> None:
    for i, p in enumerate(problems):
        p.rank = i

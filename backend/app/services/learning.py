"""Phase 5 learning loop: win/loss outcomes and AM ratings feed back into later pitches.

- Outcomes (won / lost + reason) of earlier projects in the same industry or for the same client become short
  "lessons" given to the solution, deck and script prompts (e.g. lost on price → make the commercial options
  and a small paid PoC explicit). Only categories and product names are used, never free-text notes, so internal
  details (competitors, deal values) cannot reach client-facing output.
- "Not useful" ratings with comments on earlier outputs are added as style guidance (competitor names removed).
- Every generated output records the prompt versions that produced it, so ratings can be reviewed per version.
"""
from __future__ import annotations

import re
from collections import Counter
from datetime import date, datetime, timezone

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.models import OutputFeedback, PitchProject, ProblemStatement, ProjectStatus
from app.services.llm.prompts import load_prompt

OUTCOMES = ("open", "pitched", "won", "lost", "no_decision")
CLOSED = ("won", "lost", "no_decision")
OUTCOME_REASONS = {
    "product_fit": "Product fit",
    "price": "Price / commercial terms",
    "data_privacy": "Data privacy / compliance",
    "integration_effort": "Integration effort",
    "timing_budget": "Timing / budget cycle",
    "relationship": "Relationship / sponsor",
    "competitor": "Competitor offer",
    "procurement": "Procurement process",
    "other": "Other",
}
# What the next pitch should do differently when deals were lost for this reason.
LOSS_GUIDANCE = {
    "price": "make the commercial options and a small, low-risk first phase (PoC) explicit",
    "data_privacy": "address UU PDP, consent and data protection early in the storyline",
    "integration_effort": "show a phased approach that starts with minimal integration",
    "timing_budget": "propose a small first phase that fits the current budget and a clear timeline",
    "product_fit": "tie every product to a confirmed problem; avoid generic feature lists",
    "relationship": "plan stakeholder engagement and a clear executive sponsor in the next steps",
    "competitor": "stress the differentiators documented in the toolkits (never name competitors)",
    "procurement": "explain the procurement path and what the client needs to prepare in the next steps",
}
TARGET_PROMPTS = {
    "research": ["client_research", "problem_statements", "solution_mapping"],
    "solution": ["integrated_solution"],
    "deck": ["deck_content"],
    "script": ["pitch_script"],
}
PITCH_PROMPTS = ["integrated_solution", "deck_content", "pitch_script"]
MAX_LESSON_PROJECTS = 50


class OutcomeError(ValueError):
    pass


def prompt_versions(names: list[str]) -> dict[str, str]:
    out = {}
    for n in names:
        try:
            out[n] = load_prompt(n).version
        except Exception:  # a missing prompt must not break generation
            continue
    return out


def pitch_products(project: PitchProject) -> list[str]:
    """Products in the pitch: selected products of relevant problems (what the client was offered)."""
    names = []
    for p in project.problems:
        if p.decision != "relevant":
            continue
        for m in p.mappings:
            if m.selected and m.product_name not in names:
                names.append(m.product_name)
    return names


def set_outcome(project: PitchProject, outcome: str, *, reason: str | None = None, note: str | None = None,
                competitor: str | None = None, deal_value_idr: int | None = None, pitched_at: date | None = None) -> None:
    if outcome not in OUTCOMES:
        raise OutcomeError(f"Unknown outcome '{outcome}'")
    if outcome != "open" and project.status != ProjectStatus.confirmed.value and project.confirmed_at is None:
        raise OutcomeError("Confirm the problems first; an outcome needs a confirmed pitch")
    if reason is not None and reason not in OUTCOME_REASONS:
        raise OutcomeError(f"Unknown reason '{reason}'")
    if outcome == "lost" and not reason:
        raise OutcomeError("Choose why the deal was lost; this is what the next pitches learn from")
    if deal_value_idr is not None and deal_value_idr < 0:
        raise OutcomeError("Deal value cannot be negative")
    project.outcome = outcome
    project.outcome_reason = reason if outcome in CLOSED else None
    project.outcome_note = (note or "").strip() or None
    project.outcome_competitor = (competitor or "").strip() or None if outcome in ("won", "lost") else None
    project.deal_value_idr = deal_value_idr
    if outcome != "open":
        project.pitched_at = pitched_at or project.pitched_at or date.today()
    else:
        project.pitched_at = pitched_at
    if outcome in CLOSED:
        project.outcome_at = datetime.now(timezone.utc)
        project.outcome_products = pitch_products(project)
    else:
        project.outcome_at = None
        project.outcome_products = None


def competitor_names(db: Session) -> list[str]:
    """Every competitor name recorded anywhere: used to scrub text that is reused in prompts."""
    a = db.scalars(select(PitchProject.outcome_competitor).where(PitchProject.outcome_competitor.is_not(None)))
    b = db.scalars(select(ProblemStatement.competitor_name).where(ProblemStatement.competitor_name.is_not(None)))
    return sorted({n.strip() for n in [*a, *b] if n and n.strip()}, key=len, reverse=True)


def scrub(text: str, names: list[str]) -> str:
    for n in names:
        text = re.sub(re.escape(n), "[competitor]", text, flags=re.I)
    return text


def lessons(db: Session, project: PitchProject) -> str:
    """Short guidance from earlier outcomes and ratings in the same industry (or for the same client)."""
    conds = [PitchProject.client_name_norm == project.client_name_norm]
    if project.industry:
        conds.append(PitchProject.industry.ilike(project.industry.strip()))
    past = db.scalars(select(PitchProject).where(
        or_(*conds), PitchProject.id != project.id, PitchProject.outcome.in_(["won", "lost"]))
        .order_by(PitchProject.outcome_at.desc()).limit(MAX_LESSON_PROJECTS)).all()
    lines: list[str] = []
    scope = f"the {project.industry} industry" if project.industry else "this client"
    won = [p for p in past if p.outcome == "won"]
    lost = [p for p in past if p.outcome == "lost"]
    if won:
        prods = Counter(n for p in won for n in (p.outcome_products or []))
        top = ", ".join(f"{n} ({c})" for n, c in prods.most_common(4))
        reasons = Counter(p.outcome_reason for p in won if p.outcome_reason)
        why = ", ".join(OUTCOME_REASONS[r].lower() for r, _ in reasons.most_common(2))
        lines.append(f"- {len(won)} earlier pitch(es) in {scope} were won" + (f"; products in won pitches: {top}" if top else "")
                     + (f"; main reasons: {why}" if why else "") + ".")
    if lost:
        reasons = Counter(p.outcome_reason for p in lost if p.outcome_reason)
        for r, c in reasons.most_common(3):
            tip = LOSS_GUIDANCE.get(r)
            lines.append(f"- {c} earlier pitch(es) in {scope} were lost on {OUTCOME_REASONS[r].lower()}"
                         + (f": {tip}." if tip else "."))
    comments = db.scalars(select(OutputFeedback.comment).join(PitchProject, PitchProject.id == OutputFeedback.project_id)
                          .where(or_(*conds), OutputFeedback.rating < 0, OutputFeedback.comment.is_not(None),
                                 OutputFeedback.target.in_(["solution", "deck", "script"]))
                          .order_by(OutputFeedback.created_at.desc()).limit(5)).all()
    if comments:
        names = competitor_names(db)
        lines.append("- Account Managers said about earlier drafts (style guidance only, do not quote): "
                     + " | ".join(scrub(c.strip()[:200], names) for c in comments if c.strip()))
    return "\n".join(lines)

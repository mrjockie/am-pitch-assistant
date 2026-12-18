"""Phase 5 analytics for the manager dashboard and the admin prompt-quality page.

Everything is computed on demand from existing tables (pilot scale: tens of AMs, hundreds of projects), so
there is no separate reporting store to keep in sync. `owner_id` limits every figure to one AM.
"""
from __future__ import annotations

import uuid
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.models import (
    LLMCall,
    OutputFeedback,
    PitchDraft,
    PitchProject,
    ProblemStatement,
    RadarSearch,
    RadarSignal,
    Role,
    UsageEvent,
    User,
)
from app.services.learning import OUTCOME_REASONS, pitch_products


def _rate(num: int, den: int) -> float | None:
    return round(num / den, 3) if den else None


def overview(db: Session, days: int = 90, owner_id: uuid.UUID | None = None) -> dict:
    now = datetime.now(timezone.utc)
    since = now - timedelta(days=days)
    q = select(PitchProject).where(PitchProject.created_at >= since).options(
        selectinload(PitchProject.problems).selectinload(ProblemStatement.mappings))
    if owner_id:
        q = q.where(PitchProject.owner_id == owner_id)
    projects = db.scalars(q).all()
    ids = [p.id for p in projects]
    with_draft = set(db.scalars(select(PitchDraft.project_id).where(PitchDraft.project_id.in_(ids)).distinct())) if ids else set()

    won = [p for p in projects if p.outcome == "won"]
    lost = [p for p in projects if p.outcome == "lost"]
    funnel = [
        {"stage": "Created", "count": len(projects)},
        {"stage": "Researched", "count": sum(1 for p in projects if p.research)},
        {"stage": "Confirmed", "count": sum(1 for p in projects if p.confirmed_at)},
        {"stage": "Pitch generated", "count": sum(1 for p in projects if p.id in with_draft)},
        {"stage": "Pitched", "count": sum(1 for p in projects if p.pitched_at or p.outcome in ("pitched", "won", "lost", "no_decision"))},
        {"stage": "Won", "count": len(won)},
    ]
    outcomes = {
        "won": len(won), "lost": len(lost), "no_decision": sum(1 for p in projects if p.outcome == "no_decision"),
        "open": sum(1 for p in projects if p.outcome in ("open", "pitched")),
        "win_rate": _rate(len(won), len(won) + len(lost)),
        "won_value_idr": sum(p.deal_value_idr or 0 for p in won),
        "lost_value_idr": sum(p.deal_value_idr or 0 for p in lost),
        "open_value_idr": sum(p.deal_value_idr or 0 for p in projects if p.outcome in ("open", "pitched")),
    }

    # per AM
    users = {u.id: u for u in db.scalars(select(User))}
    per_am: dict[uuid.UUID, dict] = {}
    for p in projects:
        row = per_am.setdefault(p.owner_id, {"user_id": str(p.owner_id), "name": users[p.owner_id].name if p.owner_id in users else "?",
                                             "projects": 0, "confirmed": 0, "pitches": 0, "won": 0, "lost": 0,
                                             "won_value_idr": 0, "last_activity": None})
        row["projects"] += 1
        row["confirmed"] += bool(p.confirmed_at)
        row["pitches"] += p.id in with_draft
        row["won"] += p.outcome == "won"
        row["lost"] += p.outcome == "lost"
        row["won_value_idr"] += (p.deal_value_idr or 0) if p.outcome == "won" else 0
        if row["last_activity"] is None or p.updated_at > row["last_activity"]:
            row["last_activity"] = p.updated_at
    radar_q = select(RadarSearch.owner_id, func.count(RadarSignal.id)).join(RadarSignal, RadarSignal.search_id == RadarSearch.id) \
        .where(RadarSignal.status == "converted", RadarSignal.created_at >= since).group_by(RadarSearch.owner_id)
    converted_by = dict(db.execute(radar_q).all())
    for uid, row in per_am.items():
        row["win_rate"] = _rate(row["won"], row["won"] + row["lost"])
        row["signals_converted"] = converted_by.get(uid, 0)
        row["last_activity"] = row["last_activity"].isoformat() if row["last_activity"] else None

    # per product: proposed in confirmed pitches; won / lost uses the products frozen at outcome time
    prod: dict[str, Counter] = defaultdict(Counter)
    for p in projects:
        if p.confirmed_at:
            for n in pitch_products(p):
                prod[n]["proposed"] += 1
        if p.outcome in ("won", "lost"):
            for n in p.outcome_products or []:
                prod[n][p.outcome] += 1
                if p.outcome == "won":
                    prod[n]["won_value_idr"] += p.deal_value_idr or 0
    per_product = sorted(({"product": n, "proposed": c["proposed"], "won": c["won"], "lost": c["lost"],
                           "won_value_idr": c["won_value_idr"], "win_rate": _rate(c["won"], c["won"] + c["lost"])}
                          for n, c in prod.items()), key=lambda r: (-r["proposed"], r["product"]))

    reasons = Counter(p.outcome_reason for p in lost if p.outcome_reason)
    loss_reasons = [{"reason": r, "label": OUTCOME_REASONS.get(r, r), "count": c} for r, c in reasons.most_common()]
    win_reasons = Counter(p.outcome_reason for p in won if p.outcome_reason)

    # product gaps: relevant problems in confirmed projects with no selected product — input for the product team
    gaps = []
    for p in projects:
        if not p.confirmed_at:
            continue
        for prob in p.problems:
            if prob.decision == "relevant" and not any(m.selected for m in prob.mappings):
                gaps.append({"project_id": str(p.id), "client": p.client_name, "industry": p.industry,
                             "statement": prob.statement, "gap_note": prob.gap_note})
    industries = Counter((p.industry or "Not set") for p in projects)

    # radar
    rq = select(RadarSignal.signal_type, RadarSignal.status, func.count()).join(RadarSearch, RadarSearch.id == RadarSignal.search_id) \
        .where(RadarSignal.created_at >= since).group_by(RadarSignal.signal_type, RadarSignal.status)
    if owner_id:
        rq = rq.where(RadarSearch.owner_id == owner_id)
    by_type: dict[str, Counter] = defaultdict(Counter)
    for stype, status, n in db.execute(rq):
        by_type[stype]["found"] += n
        by_type[stype][status] += n
    found = sum(c["found"] for c in by_type.values())
    conv = sum(c["converted"] for c in by_type.values())
    converted_projects = [p for p in projects if p.meeting_notes and p.meeting_notes.startswith("From opportunity radar")]
    radar = {
        "signals": found, "converted": conv, "conversion_rate": _rate(conv, found),
        "dismissed": sum(c["dismissed"] for c in by_type.values()),
        "won_from_radar": sum(1 for p in converted_projects if p.outcome == "won"),
        "by_type": [{"type": t, "found": c["found"], "converted": c["converted"]} for t, c in sorted(by_type.items())],
    }

    # usage: weekly active users and actions, last 8 weeks
    week0 = (now - timedelta(days=now.weekday())).replace(hour=0, minute=0, second=0, microsecond=0) - timedelta(weeks=7)
    uq = select(UsageEvent.user_id, UsageEvent.event, UsageEvent.created_at).where(UsageEvent.created_at >= week0)
    if owner_id:
        uq = uq.where(UsageEvent.user_id == owner_id)
    weeks = [{"week": (week0 + timedelta(weeks=i)).date().isoformat(), "active_users": set(), "actions": 0} for i in range(8)]
    events = Counter()
    for uid, ev, at in db.execute(uq):
        i = min(7, max(0, (at - week0).days // 7))
        weeks[i]["actions"] += 1
        if uid:
            weeks[i]["active_users"].add(uid)
        if at >= since:
            events[ev] += 1
    usage = {"weeks": [{**w, "active_users": len(w["active_users"])} for w in weeks],
             "events": [{"event": e, "count": c} for e, c in events.most_common()]}

    # feedback
    fq = select(OutputFeedback.target, OutputFeedback.rating, func.count()).where(OutputFeedback.created_at >= since) \
        .group_by(OutputFeedback.target, OutputFeedback.rating)
    if owner_id:
        fq = fq.where(OutputFeedback.user_id == owner_id)
    fb: dict[str, Counter] = defaultdict(Counter)
    for target, rating, n in db.execute(fq):
        fb[target]["up" if rating > 0 else "down"] += n
    feedback = [{"target": t, "up": c["up"], "down": c["down"], "satisfaction": _rate(c["up"], c["up"] + c["down"])}
                for t, c in sorted(fb.items())]

    return {
        "days": days, "since": since.isoformat(), "scope": "am" if owner_id else "all",
        "funnel": funnel, "outcomes": outcomes,
        "per_am": sorted(per_am.values(), key=lambda r: (-r["won_value_idr"], -r["projects"])),
        "per_product": per_product, "loss_reasons": loss_reasons,
        "win_reasons": [{"reason": r, "label": OUTCOME_REASONS.get(r, r), "count": c} for r, c in win_reasons.most_common()],
        "gaps": {"count": len(gaps), "items": gaps[:15]},
        "industries": [{"industry": i, "count": c} for i, c in industries.most_common(8)],
        "radar": radar, "usage": usage, "feedback": feedback,
    }


def project_rows(db: Session, days: int = 365, owner_id: uuid.UUID | None = None) -> list[dict]:
    """One row per project for the CSV export."""
    since = datetime.now(timezone.utc) - timedelta(days=days)
    q = select(PitchProject).where(PitchProject.created_at >= since).order_by(PitchProject.created_at) \
        .options(selectinload(PitchProject.problems).selectinload(ProblemStatement.mappings))
    if owner_id:
        q = q.where(PitchProject.owner_id == owner_id)
    users = {u.id: u.name for u in db.scalars(select(User))}
    rows = []
    for p in db.scalars(q):
        rows.append({
            "created": p.created_at.date().isoformat(), "owner": users.get(p.owner_id, ""), "client": p.client_name,
            "industry": p.industry or "", "persona": p.persona or "", "status": p.status, "outcome": p.outcome,
            "reason": OUTCOME_REASONS.get(p.outcome_reason, "") if p.outcome_reason else "",
            "deal_value_idr": p.deal_value_idr or "", "pitched_at": p.pitched_at.isoformat() if p.pitched_at else "",
            "products": "; ".join(p.outcome_products or pitch_products(p)),
        })
    return rows


def prompt_quality(db: Session, days: int = 180) -> list[dict]:
    """Per prompt name + version: AM ratings of the outputs it produced, plus call health from the LLM log."""
    since = datetime.now(timezone.utc) - timedelta(days=days)
    stats: dict[tuple[str, str], dict] = {}

    def row(name: str, version: str) -> dict:
        return stats.setdefault((name, version), {"prompt": name, "version": version, "up": 0, "down": 0, "comments": [],
                                                  "calls": 0, "errors": 0, "avg_latency_ms": None, "avg_tokens_out": None})

    for fb in db.scalars(select(OutputFeedback).where(OutputFeedback.created_at >= since).order_by(OutputFeedback.created_at.desc())):
        for name, version in (fb.prompt_versions or {}).items():
            r = row(name, version)
            r["up" if fb.rating > 0 else "down"] += 1
            if fb.comment and fb.rating < 0 and len(r["comments"]) < 5:
                r["comments"].append(fb.comment[:300])
    cq = select(LLMCall.prompt_name, LLMCall.prompt_version, func.count(), func.count().filter(LLMCall.status != "ok"),
                func.avg(LLMCall.latency_ms), func.avg(LLMCall.tokens_out)) \
        .where(LLMCall.created_at >= since).group_by(LLMCall.prompt_name, LLMCall.prompt_version)
    for name, version, n, errors, lat, tok in db.execute(cq):
        r = row(name, version)
        r.update(calls=n, errors=errors, avg_latency_ms=round(lat) if lat is not None else None,
                 avg_tokens_out=round(tok) if tok is not None else None)
    out = []
    for r in stats.values():
        r["satisfaction"] = _rate(r["up"], r["up"] + r["down"])
        r["error_rate"] = _rate(r["errors"], r["calls"])
        out.append(r)
    return sorted(out, key=lambda r: (r["prompt"], r["version"]), reverse=False)


def is_manager(user: User) -> bool:
    return user.role in (Role.manager, Role.admin)

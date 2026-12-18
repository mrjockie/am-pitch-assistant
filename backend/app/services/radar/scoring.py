"""Relevance score for a radar signal (0-100), computed in code so it is explainable and testable.

    fit       up to 55  best product fit from the knowledge base: strong 1.0, partial 0.6, none 0
    type      up to 20  tender 1.0, expansion / digital_initiative 0.8, regulation 0.7, news 0.5, hiring 0.4
    recency   up to 15  published <=30 days 1.0, <=90 days 0.6, <=365 days 0.3, older 0, unknown 0.4
    deadline  up to 10  open deadline 10, no deadline 5, deadline passed 0 (flagged "closed")

The breakdown is stored with the signal and shown in the UI.
"""
from __future__ import annotations

from datetime import date

FIT_MAX, TYPE_MAX, RECENCY_MAX, DEADLINE_MAX = 55, 20, 15, 10
FIT_WEIGHT = {"strong": 1.0, "partial": 0.6}
TYPE_WEIGHT = {"tender": 1.0, "expansion": 0.8, "digital_initiative": 0.8, "regulation": 0.7, "news": 0.5, "hiring": 0.4}


def recency_weight(published: date | None, today: date) -> tuple[float, str]:
    if published is None:
        return 0.4, "publication date unknown"
    age = (today - published).days
    if age <= 30:
        return 1.0, f"{max(age, 0)} days old"
    if age <= 90:
        return 0.6, f"{age} days old"
    if age <= 365:
        return 0.3, f"{age} days old"
    return 0.0, f"{age} days old"


def score_signal(signal_type: str, products: list[dict], published: date | None, deadline: date | None,
                 today: date | None = None) -> tuple[int, dict]:
    today = today or date.today()
    best = max((FIT_WEIGHT.get(p.get("fit"), 0.0) for p in products), default=0.0)
    best_names = [p["product_name"] for p in products if FIT_WEIGHT.get(p.get("fit"), 0.0) == best and best > 0]
    fit_pts = round(FIT_MAX * best)
    type_pts = round(TYPE_MAX * TYPE_WEIGHT.get(signal_type, 0.5))
    rec_w, rec_note = recency_weight(published, today)
    rec_pts = round(RECENCY_MAX * rec_w)
    closed = deadline is not None and deadline < today
    if deadline is None:
        dl_pts, dl_note = DEADLINE_MAX // 2, "no deadline stated"
    elif closed:
        dl_pts, dl_note = 0, f"deadline passed ({deadline.isoformat()})"
    else:
        dl_pts, dl_note = DEADLINE_MAX, f"{(deadline - today).days} days left"
    breakdown = {
        "fit": {"points": fit_pts, "max": FIT_MAX,
                "note": (f"{'strong' if best == 1.0 else 'partial'} fit: {', '.join(best_names)}" if best_names
                         else "no matching product in the knowledge base")},
        "type": {"points": type_pts, "max": TYPE_MAX, "note": signal_type},
        "recency": {"points": rec_pts, "max": RECENCY_MAX, "note": rec_note},
        "deadline": {"points": dl_pts, "max": DEADLINE_MAX, "note": dl_note},
        "closed": closed,
    }
    total = max(0, min(100, fit_pts + type_pts + rec_pts + dl_pts))
    return total, breakdown

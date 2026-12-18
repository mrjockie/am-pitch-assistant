"""Offline (LLM_PROVIDER=fake) handlers for the opportunity radar, driven by seed/radar/signals.json.

The fake web search answers like the real prompt asks Claude to: one "SIGNAL:" line per item, each cited to its
(fictional) source URL. Everything downstream (extraction, validation, mapping, scoring) runs the real code.
"""
from __future__ import annotations

import json
import re
from datetime import date, timedelta
from typing import Any

from app.services.llm.client import WebResearchResult

_STOP = {"with", "that", "from", "this", "have", "their", "which", "more", "less", "into", "over", "does", "when",
         "where", "about", "they", "data", "high", "need", "needs", "yang", "untuk", "dengan", "plans", "will"}


def _tokens(text: str) -> set[str]:
    return {t for t in re.findall(r"[a-z0-9]+", (text or "").lower()) if len(t) > 3} - _STOP


def load_seed_signals() -> list[dict]:
    from app.config import REPO_ROOT

    path = REPO_ROOT / "seed" / "radar" / "signals.json"
    try:
        return json.loads(path.read_text(encoding="utf-8"))["signals"]
    except (OSError, ValueError, KeyError):
        return []


def _norm(name: str) -> str:
    from app.services.projects.workflow import normalize_client_name

    return normalize_client_name(name or "")


def matches(sig: dict, variables: dict[str, Any]) -> bool:
    if variables.get("mode") == "client":
        client = _norm(variables.get("client_name") or "")
        org = _norm(sig.get("organization") or "")
        return bool(client) and (client == org or client in org)
    kw = _tokens(variables.get("keywords") or "")
    industry = (variables.get("industry") or "").strip().lower()
    hay = _tokens(" ".join([sig.get("keywords", ""), sig.get("headline", ""), sig.get("summary", "")]))
    overlap = len(kw & hay)
    industry_ok = bool(industry) and industry == (sig.get("industry") or "").lower()
    if kw and industry:
        return (industry_ok and overlap >= 1) or overlap >= 2
    if kw:
        return overlap >= 1
    if industry:
        return industry_ok
    return True


def fake_radar_search(variables: dict[str, Any]) -> WebResearchResult:
    today = date.fromisoformat(variables.get("today") or date.today().isoformat())
    segments: list[tuple[str, list[str]]] = []
    results: list[dict] = []
    for sig in load_seed_signals():
        if not matches(sig, variables):
            continue
        published = (today - timedelta(days=sig["days_ago"])).isoformat() if sig.get("days_ago") is not None else "unknown"
        page_age = published if published != "unknown" else None
        deadline = (today + timedelta(days=sig["deadline_in_days"])).isoformat() if sig.get("deadline_in_days") is not None else "none"
        results.append({"url": sig["url"], "title": sig["source_title"], "page_age": page_age})
        line = " | ".join([
            f"SIGNAL: {sig['signal_type']}", sig.get("organization") or "", sig["headline"], sig["summary"],
            f"published {published}", f"deadline {deadline}", f"value {sig.get('value') or 'none'}",
        ])
        segments.append((line + "\n", [sig["url"]]))
    if not results:
        segments.append(("NO SIGNALS FOUND in the offline demo data for this search.\n", []))
    return WebResearchResult(segments=segments, results=results, raw={"fake": True}, tokens_in=0, tokens_out=0, model="fake")


def _none(v: str) -> str | None:
    v = (v or "").strip()
    return None if v.lower() in ("", "none", "unknown", "null", "n/a") else v


def fake_radar_signals(variables: dict[str, Any]) -> dict:
    signals = []
    for raw in (variables.get("notes") or "").splitlines():
        if not raw.startswith("SIGNAL:"):
            continue
        sids = re.findall(r"\[(S\d+)\]", raw)
        line = re.sub(r"\s*\[S\d+\]", "", raw)[len("SIGNAL:"):].strip()
        parts = [p.strip() for p in line.split(" | ")]
        if len(parts) < 7 or not sids:
            continue
        stype, org, headline, summary, published, deadline, value = parts[:7]
        signals.append({
            "source_ids": sids, "signal_type": stype, "organization": _none(org), "title": headline,
            "summary": summary, "published_date": _none(published.removeprefix("published")),
            "deadline": _none(deadline.removeprefix("deadline")), "value": _none(value.removeprefix("value")),
        })
    return {"signals": signals}


def fake_signal_mapping(variables: dict[str, Any]) -> dict:
    mappings = []
    for gid, body in re.findall(r'<signal id="(G\d+)">(.*?)</signal>', variables.get("signals", ""), re.S):
        text = re.search(r"<need>(.*?)</need>", body, re.S)
        terms = re.search(r"<glossary_translations>(.*?)</glossary_translations>", body, re.S)
        q = _tokens((text.group(1) if text else "") + " " + (terms.group(1) if terms else ""))
        scored = []
        for pid, product, ptext in re.findall(r'<passage id="(P\d+)" product="([^"]*)"[^>]*>\n(.*?)\n</passage>', body, re.S):
            overlap = len(q & set(re.findall(r"[a-z0-9]+", ptext.lower())))
            if overlap >= 2:
                scored.append((overlap, pid, product, ptext))
        scored.sort(key=lambda x: -x[0])
        by_product: dict[str, list] = {}
        for overlap, pid, product, ptext in scored:
            if product not in by_product and len(by_product) >= 2:
                continue
            by_product.setdefault(product, []).append((overlap, pid, ptext))
        products = []
        for product, items in by_product.items():
            first = re.split(r"(?<=[.!?])\s+", items[0][2].strip().replace("\n", " "))[0][:200]
            products.append({"passage_ids": [pid for _, pid, _ in items[:2]],
                             "rationale": f"(offline demo) {product}: {first}",
                             "fit": "strong" if items[0][0] >= 4 else "partial"})
        mappings.append({"signal_id": gid, "products": products})
    return {"mappings": mappings}


HANDLERS = {"radar_signals": fake_radar_signals, "signal_mapping": fake_signal_mapping}
WEB_HANDLERS = {"radar_search": fake_radar_search}

"""Run a saved radar search: collect → extract → validate → map to products → score → store → alert.

Grounding rules enforced here (not only in prompts):
- a signal must cite a source id that a connector really returned, otherwise it is dropped;
- a deadline or value is kept only if it also appears in the cited source lines (else blanked, with a warning);
- products come from the cited toolkit passage, never from the model's text;
- one signal per URL per search: a URL seen in an earlier run is not stored or alerted again.
"""
from __future__ import annotations

import hashlib
import html
import logging
import re
import uuid
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import SessionLocal
from app.models import Job, JobStatus, Notification, RadarSearch, RadarSignal
from app.services.glossary import translations as glossary_translations
from app.services.llm.client import CallContext, get_llm
from app.services.llm.schemas import SIGNAL_TYPES, RadarSignalsOut, SignalDraft, SignalMappingOut
from app.services.projects.mapping import citation_snapshot
from app.services.projects.research import _publisher, format_sources
from app.services.radar.connectors import ConnectorResult, active_connectors, target_text
from app.services.radar.scoring import score_signal
from app.services.search import SearchFilters, SearchHit, search
from app.worker.queue import JobContext, enqueue, handler

log = logging.getLogger(__name__)

RADAR_JOB = "radar_run"
SCHEDULES = {"daily": timedelta(days=1), "weekly": timedelta(days=7)}
SIGNALS_PER_MAPPING_CALL = 8
PASSAGES_PER_SIGNAL = 5


def url_hash(url: str) -> str:
    norm = re.sub(r"#.*$", "", url.strip()).rstrip("/").lower()
    norm = re.sub(r"^https?://(www\.)?", "", norm)
    return hashlib.sha256(norm.encode()).hexdigest()


def next_run(schedule: str, now: datetime) -> datetime | None:
    step = SCHEDULES.get(schedule)
    return now + step if step else None


# ------------------------------------------------------------------ validation
@dataclass
class Candidate:
    url: str
    source_title: str | None
    page_age: str | None
    connector: str
    signal_type: str
    organization: str | None
    title: str
    summary: str | None
    published_date: date | None
    deadline: date | None
    value_text: str | None
    products: list[dict] = field(default_factory=list)


def _parse_date(raw: str | None) -> date | None:
    m = re.search(r"\d{4}-\d{2}-\d{2}", raw or "")
    if not m:
        return None
    try:
        return date.fromisoformat(m.group(0))
    except ValueError:
        return None


def cited_lines(notes: str, sids: list[str]) -> str:
    """The note lines that carry one of these source markers: the evidence a figure must appear in."""
    marks = {f"[{s}]" for s in sids}
    return "\n".join(line for line in notes.splitlines() if any(m in line for m in marks))


def _date_supported(d: date, evidence: str) -> bool:
    if d.isoformat() in evidence:
        return True
    tokens = set(re.findall(r"\d+", evidence))
    return str(d.year) in tokens and (str(d.day) in tokens or f"{d.day:02d}" in tokens)


def _value_supported(value: str, evidence: str) -> bool:
    digits = re.findall(r"\d+", value)
    tokens = set(re.findall(r"\d+", evidence))
    return bool(digits) and all(g in tokens for g in digits)


def validate_signals(drafts: list[SignalDraft], result: ConnectorResult, search: RadarSearch,
                     today: date) -> tuple[list[Candidate], list[str]]:
    by_sid = {s["sid"]: s for s in result.sources}
    out: list[Candidate] = []
    warnings: list[str] = []
    for d in drafts:
        sids = []
        for raw in d.source_ids:
            sid = raw.strip().strip("[]").upper()
            sid = f"S{sid}" if sid.isdigit() else sid
            if sid in by_sid and sid not in sids:
                sids.append(sid)
        if not sids:
            warnings.append(f"Dropped \u201c{d.title[:80]}\u201d: no valid source")
            continue
        stype = (d.signal_type or "").strip().lower().replace(" ", "_").replace("-", "_")
        if stype not in SIGNAL_TYPES:
            stype = "news"
        if search.signal_types and stype not in search.signal_types:
            continue
        src = by_sid[sids[0]]
        evidence = cited_lines(result.notes, sids)
        published = _parse_date(d.published_date) or _parse_date(src.get("page_age"))
        if published and published > today + timedelta(days=1):
            published = None
        deadline = _parse_date(d.deadline)
        if deadline and not _date_supported(deadline, evidence):
            warnings.append(f"Deadline removed for \u201c{d.title[:80]}\u201d: not found in the source text")
            deadline = None
        value = (d.value or "").strip() or None
        if value and not _value_supported(value, evidence):
            warnings.append(f"Value removed for \u201c{d.title[:80]}\u201d: not found in the source text")
            value = None
        org = (d.organization or "").strip() or (search.client_name if search.mode == "client" else None)
        out.append(Candidate(
            url=src["url"], source_title=src.get("title"), page_age=src.get("page_age"), connector=result.name,
            signal_type=stype, organization=org, title=d.title.strip()[:500], summary=(d.summary or "").strip() or None,
            published_date=published, deadline=deadline, value_text=value[:255] if value else None,
        ))
    return out, warnings


# ------------------------------------------------------------------ product mapping
def _need_text(c: Candidate) -> str:
    return f"{c.title}. {c.summary or ''}".strip()


def map_products(db: Session, cands: list[Candidate], ctx: CallContext) -> int:
    """Fill `products` on each candidate from toolkit passages. Returns the number of dropped citations."""
    dropped = 0
    for start in range(0, len(cands), SIGNALS_PER_MAPPING_CALL):
        batch = cands[start:start + SIGNALS_PER_MAPPING_CALL]
        pid_of: dict[uuid.UUID, str] = {}
        per_signal: dict[str, dict[str, SearchHit]] = {}
        blocks = []
        for i, c in enumerate(batch, start=1):
            gid = f"G{i}"
            need = _need_text(c)
            extra = glossary_translations(db, need)
            query = f"{need} ({'; '.join(extra)})" if extra else need
            hits = search(db, query, k=PASSAGES_PER_SIGNAL, filters=SearchFilters())
            cands_map: dict[str, SearchHit] = {}
            passages = []
            for h in hits:
                pid = pid_of.setdefault(h.chunk_id, f"P{len(pid_of) + 1}")
                cands_map[pid] = h
                passages.append(f'<passage id="{pid}" product="{html.escape(h.product_name, quote=True)}" '
                                f'source="{html.escape(h.citation_label(), quote=True)}">\n{h.text}\n</passage>')
            per_signal[gid] = cands_map
            blocks.append(f'<signal id="{gid}">\n<need>{html.escape(need, quote=False)}</need>\n'
                          + (f"<glossary_translations>{'; '.join(extra)}</glossary_translations>\n" if extra else "")
                          + ("\n".join(passages) if passages else "(no passages found)") + "\n</signal>")
        if not any(per_signal.values()):
            continue
        out = get_llm().structured("signal_mapping", SignalMappingOut, ctx, signals="\n\n".join(blocks))
        by_gid = {m.signal_id.strip(): m for m in out.mappings}
        for i, c in enumerate(batch, start=1):
            gid = f"G{i}"
            m = by_gid.get(gid)
            grouped: dict[uuid.UUID, dict] = {}
            for match in (m.products if m else []):
                for raw in match.passage_ids:
                    pid = raw.strip().strip("[]").upper()
                    pid = f"P{pid}" if pid.isdigit() else pid
                    hit = per_signal[gid].get(pid)
                    if hit is None:
                        dropped += 1
                        continue
                    g = grouped.setdefault(hit.toolkit_id, {"toolkit_id": str(hit.toolkit_id), "product_name": hit.product_name,
                                                            "fit": "partial", "rationale": match.rationale, "citations": []})
                    if match.fit == "strong":
                        g["fit"] = "strong"
                    if hit.chunk_id not in {x["chunk_id"] for x in g["citations"]}:
                        g["citations"].append(citation_snapshot(hit))
            c.products = sorted(grouped.values(), key=lambda g: g["fit"] != "strong")
    return dropped


# ------------------------------------------------------------------ run
def alert_worthy(search_obj: RadarSearch, signals: list[RadarSignal]) -> list[RadarSignal]:
    return sorted((s for s in signals if s.score >= search_obj.alert_min_score and not s.score_breakdown.get("closed")),
                  key=lambda s: -s.score)


def notify(db: Session, user_id: uuid.UUID, search_obj: RadarSearch, signals: list[RadarSignal]) -> Notification | None:
    """One in-app notification per run, listing the new signals at or above the search's alert threshold."""
    hot = alert_worthy(search_obj, signals)
    if not hot:
        return None
    n = len(hot)
    body = "\n".join(f"{s.score} \u00b7 {s.organization or 'Unknown organisation'}: {s.title}" for s in hot[:3])
    if n > 3:
        body += f"\n\u2026and {n - 3} more"
    note = Notification(user_id=user_id, kind="radar", link=f"/radar/{search_obj.id}", body=body,
                        title=f"{n} new opportunit{'y' if n == 1 else 'ies'} \u2014 {search_obj.name}")
    db.add(note)
    return note


def run_search(search_id: uuid.UUID, ctx: CallContext, progress=lambda *a: None, today: date | None = None) -> dict:
    today = today or date.today()
    now = datetime.now(timezone.utc)
    with SessionLocal() as db:
        s = db.get(RadarSearch, search_id)
        if s is None:
            raise ValueError("Radar search not found")
        connectors = active_connectors()
        summary: dict = {"found": 0, "new": 0, "duplicates": 0, "alerts": 0, "warnings": [], "connectors": {}, "error": None}
        candidates: list[Candidate] = []
        failures = 0
        for i, conn in enumerate(connectors):
            progress(0.1 + 0.5 * i / max(len(connectors), 1), f"Searching: {conn.name}")
            try:
                result = conn.collect(s, today, ctx)
                summary["warnings"].extend(result.warnings)
                drafts: list[SignalDraft] = []
                if result.sources:
                    out = get_llm().structured("radar_signals", RadarSignalsOut, ctx, mode=s.mode, target=target_text(s),
                                               notes=result.notes, sources=format_sources(result.sources))
                    drafts = out.signals
                found, warns = validate_signals(drafts, result, s, today)
                summary["warnings"].extend(warns)
                summary["connectors"][conn.name] = {"sources": len(result.sources), "signals": len(found)}
                candidates.extend(found)
            except Exception as e:
                failures += 1
                log.exception("Radar connector %s failed", conn.name)
                summary["connectors"][conn.name] = {"error": f"{type(e).__name__}: {e}"[:300]}
        if connectors and failures == len(connectors):
            summary["error"] = "All sources failed; see the connector errors."
        summary["found"] = len(candidates)

        # one signal per URL: drop repeats in this run and URLs stored by earlier runs
        known = set(db.scalars(select(RadarSignal.url_hash).where(RadarSignal.search_id == s.id)))
        fresh: list[tuple[str, Candidate]] = []
        for c in candidates:
            h = url_hash(c.url)
            if h in known:
                summary["duplicates"] += 1
                continue
            known.add(h)
            fresh.append((h, c))

        progress(0.7, "Matching products")
        if fresh:
            summary["dropped_citations"] = map_products(db, [c for _, c in fresh], ctx)
        progress(0.9, "Scoring")
        stored: list[RadarSignal] = []
        for h, c in fresh:
            score, breakdown = score_signal(c.signal_type, c.products, c.published_date, c.deadline, today)
            sig = RadarSignal(
                search_id=s.id, url=c.url, url_hash=h, source_title=c.source_title, publisher=_publisher(c.url),
                connector=c.connector, signal_type=c.signal_type, organization=c.organization, title=c.title,
                summary=c.summary, published_date=c.published_date, deadline=c.deadline, value_text=c.value_text,
                retrieved_at=now, score=score, score_breakdown=breakdown, products=c.products, status="new",
            )
            db.add(sig)
            stored.append(sig)
        summary["new"] = len(stored)
        notify(db, s.owner_id, s, stored)
        summary["alerts"] = len(alert_worthy(s, stored))
        summary["warnings"] = summary["warnings"][:30]
        s.last_run_at = now
        s.last_run_summary = summary
        if s.schedule in SCHEDULES:
            s.next_run_at = next_run(s.schedule, now)
        db.commit()
        if summary["error"]:
            raise RuntimeError(summary["error"])
        return summary


@handler(RADAR_JOB)
def _radar_job(job: JobContext) -> None:
    search_id = uuid.UUID(job.payload["search_id"])
    user_id = uuid.UUID(job.payload["user_id"]) if job.payload.get("user_id") else None
    run_search(search_id, CallContext(job_id=job.job_id, user_id=user_id), job.progress)


# ------------------------------------------------------------------ scheduler
def pending_job(db: Session, search_id: uuid.UUID) -> Job | None:
    return db.scalar(select(Job).where(
        Job.type == RADAR_JOB, Job.status.in_([JobStatus.queued, JobStatus.running]),
        Job.payload["search_id"].astext == str(search_id)).limit(1))


def enqueue_run(db: Session, s: RadarSearch, user_id: uuid.UUID | None) -> Job:
    existing = pending_job(db, s.id)
    if existing is not None:
        return existing
    return enqueue(db, RADAR_JOB, {"search_id": str(s.id), "user_id": str(user_id) if user_id else None},
                   created_by=user_id)


def enqueue_due_searches(db: Session, now: datetime | None = None) -> int:
    """Queue a run for every scheduled search whose next_run_at has passed. Called by the worker loop."""
    now = now or datetime.now(timezone.utc)
    due = db.scalars(select(RadarSearch).where(RadarSearch.schedule.in_(list(SCHEDULES)),
                                               RadarSearch.next_run_at.is_not(None), RadarSearch.next_run_at <= now)
                     .with_for_update(skip_locked=True)).all()
    for s in due:
        enqueue_run(db, s, s.owner_id)
        s.next_run_at = next_run(s.schedule, now)  # moved forward now, so a slow run is not queued twice
    db.commit()
    return len(due)

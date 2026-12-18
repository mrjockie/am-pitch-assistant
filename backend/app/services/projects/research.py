"""Client & industry research job.

1. Web research (strong model + web search) -> notes whose claims carry [S#] markers to real search results.
2. Structuring (strong model) -> client overview, industry context and problem statements citing S-ids.
3. Validation in code: unknown source ids are removed; AI problems without a valid source are dropped;
   problems the AM already marked as served / not relevant (feedback) are not proposed again.
4. Solution mapping for every unmapped problem (see mapping.py).
"""
from __future__ import annotations

import logging
import re
import uuid
from datetime import datetime, timezone

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.db import SessionLocal
from app.models import ClientFeedback, PitchProject, ProblemStatement, ProjectStatus as S, ResearchSource
from app.services.learning import TARGET_PROMPTS, prompt_versions
from app.services.llm.client import CallContext, get_llm
from app.services.llm.schemas import ResearchStructured
from app.services.projects.mapping import map_problems
from app.services.projects.snapshots import take_snapshot
from app.services.projects.workflow import transition
from app.worker.queue import JobContext, handler

log = logging.getLogger(__name__)

RESEARCH_JOB = "research_project"
MAP_JOB = "map_problems"
TARGET_PROBLEMS = 5
DUPLICATE_THRESHOLD = 0.6

_STOP = {"the", "and", "for", "with", "that", "this", "are", "from", "its", "their", "which", "into", "over",
         "yang", "dan", "untuk", "dengan", "di", "ke", "dari", "is", "of", "in", "to", "a", "an", "on", "by"}


def _tokens(text: str) -> set[str]:
    return {t for t in re.findall(r"[a-z0-9]+", text.lower()) if t not in _STOP and len(t) > 2}


def similarity(a: str, b: str) -> float:
    ta, tb = _tokens(a), _tokens(b)
    if not ta or not tb:
        return 0.0
    return len(ta & tb) / len(ta | tb)


def is_duplicate(statement: str, others: list[str], threshold: float = DUPLICATE_THRESHOLD) -> bool:
    return any(similarity(statement, o) >= threshold for o in others)


def load_feedback(db: Session, project: PitchProject) -> list[ClientFeedback]:
    """Feedback on this client (any decision) plus 'not relevant' feedback from other clients in the industry."""
    conds = [ClientFeedback.client_name_norm == project.client_name_norm]
    if project.industry:
        conds.append((ClientFeedback.industry == project.industry) & (ClientFeedback.decision == "not_relevant"))
    return list(db.scalars(
        select(ClientFeedback).where(or_(*conds)).order_by(ClientFeedback.created_at.desc()).limit(40)
    ))


def feedback_prompt_text(project: PitchProject, rows: list[ClientFeedback]) -> tuple[str, str]:
    """(text for the research prompt, exclusion list for the structuring prompt).
    Competitor names stay internal: they are used as context only and never put on client-facing output."""
    if not rows:
        return "(none)", "(none)"
    lines, excl = [], []
    for r in rows:
        same_client = r.client_name_norm == project.client_name_norm
        if r.decision == "served":
            who = "Telkomsel" if r.served_by == "telkomsel" else f"a competitor ({r.competitor_name})"
            lines.append(f"- Already served by {who}: {r.statement}")
        else:
            scope = "for this client" if same_client else f"for another {r.industry} client"
            lines.append(f"- Not relevant {scope}: {r.statement}" + (f" (reason: {r.reason})" if r.reason else ""))
        if same_client or r.decision == "not_relevant":
            excl.append(f"- {r.statement}")
    return "\n".join(lines), "\n".join(excl)


def format_sources(sources: list[dict]) -> str:
    if not sources:
        return "(no sources found)"
    return "\n".join(
        f"{s['sid']}: {s.get('title') or '(untitled)'} | {s['url']}" + (f" | published {s['page_age']}" if s.get("page_age") else "")
        for s in sources
    )


def _publisher(url: str) -> str | None:
    m = re.match(r"https?://(?:www\.)?([^/]+)", url)
    return m.group(1) if m else None


def run_research(project_id: uuid.UUID, ctx: CallContext, progress=lambda f, m=None: None) -> None:
    llm = get_llm()
    with SessionLocal() as db:
        project = db.get(PitchProject, project_id)
        if project is None:
            raise LookupError(f"Project {project_id} not found")
        if project.status != S.researching.value:
            raise RuntimeError(f"Project is '{project.status}', expected 'researching'")
        feedback = load_feedback(db, project)
        fb_text, exclusions = feedback_prompt_text(project, feedback)
        excluded_statements = [r.statement for r in feedback
                               if r.client_name_norm == project.client_name_norm or r.decision == "not_relevant"]
        params = dict(client_name=project.client_name, industry=project.industry or "",
                      persona=project.persona or "(not specified)", meeting_notes=project.meeting_notes or "(none)")

    progress(0.1, "Searching the web for client and industry information")
    notes = llm.web_research("client_research", ctx, max_uses=8, prior_feedback=fb_text, **params)

    progress(0.45, f"Writing problem statements from {len(notes.sources)} sources")
    structured = llm.structured(
        "problem_statements", ResearchStructured, ctx, notes=notes.text or "(no findings)",
        sources=format_sources(notes.sources), exclusions=exclusions, target_count=str(TARGET_PROBLEMS),
        client_name=params["client_name"], industry=params["industry"] or "(not specified)", persona=params["persona"],
    )

    progress(0.6, "Checking sources")
    now = datetime.now(timezone.utc)
    with SessionLocal() as db:
        project = db.get(PitchProject, project_id)
        # Sources: add new URLs; reuse rows for URLs seen in an earlier run of this project.
        existing = {s.url: s for s in project.sources}
        next_ordinal = max((s.ordinal for s in project.sources), default=0) + 1
        sid_map: dict[str, ResearchSource] = {}
        for src in notes.sources:
            row = existing.get(src["url"])
            if row is None:
                row = ResearchSource(project_id=project.id, ordinal=next_ordinal, url=src["url"], title=src.get("title"),
                                     publisher=_publisher(src["url"]), page_age=src.get("page_age"), retrieved_at=now)
                db.add(row)
                next_ordinal += 1
                existing[src["url"]] = row
            else:
                row.retrieved_at = now
            sid_map[src["sid"]] = row
        db.flush()

        def resolve(ids: list[str]) -> list[uuid.UUID]:
            out: list[uuid.UUID] = []
            for raw in ids:
                row = sid_map.get(raw.strip().strip("[]").upper())
                if row is not None and row.id not in out:
                    out.append(row.id)
            return out

        # Re-run: keep AM-written and already-decided problems; replace pending AI ones.
        for p in list(project.problems):
            if p.origin == "ai" and p.decision == "pending":
                db.delete(p)
        db.flush()
        db.expire(project, ["problems"])
        kept = list(project.problems)
        kept_statements = [p.statement for p in kept]

        dropped: list[dict] = []
        added = 0
        rank = max((p.rank for p in kept), default=-1) + 1
        for draft in structured.problems:
            statement = draft.statement.strip()
            if not statement:
                continue
            source_ids = resolve(draft.source_ids)
            if not source_ids:
                dropped.append({"statement": statement, "reason": "no valid source"})
                continue
            if is_duplicate(statement, excluded_statements):
                dropped.append({"statement": statement, "reason": "already served or marked not relevant earlier"})
                continue
            if is_duplicate(statement, kept_statements):
                dropped.append({"statement": statement, "reason": "duplicate of an existing problem"})
                continue
            db.add(ProblemStatement(
                project_id=project.id, statement=statement, evidence=draft.evidence, source_ids=source_ids,
                category=draft.category if draft.category in ("client_specific", "industry_wide") else "industry_wide",
                confidence=draft.confidence if draft.confidence in ("high", "medium", "low") else "low",
                persona_relevance=draft.persona_relevance, origin="ai", rank=rank,
            ))
            kept_statements.append(statement)
            rank += 1
            added += 1

        project.research = {
            "client_overview": {"text": structured.client_overview.point,
                                "source_ids": [str(x) for x in resolve(structured.client_overview.source_ids)]},
            "client_industry": structured.client_industry,
            "industry_context": [{"text": c.point, "source_ids": [str(x) for x in resolve(c.source_ids)]}
                                 for c in structured.industry_context],
            "unknowns": structured.unknowns,
            "dropped": dropped,
            "prior_feedback_used": len(feedback),
            "new_problems": added,
            "researched_at": now.isoformat(),
            "prompt_versions": prompt_versions(TARGET_PROMPTS["research"]),
            "warning": None if len(kept_statements) >= TARGET_PROBLEMS else
                       f"Only {len(kept_statements)} problem statements could be supported by sources.",
        }
        if not project.industry and structured.client_industry:
            project.industry = structured.client_industry[:128]
        db.commit()

        progress(0.7, "Mapping problems to products in the knowledge base")
        db.expire(project, ["problems"])
        to_map = [p for p in project.problems if p.mapping_status in ("pending", "failed")]
        for p in to_map:
            p.mapping_status = "mapping"
        db.commit()
        try:
            map_problems(db, project, to_map, ctx)
        except Exception:
            db.rollback()
            for p in db.scalars(select(ProblemStatement).where(ProblemStatement.id.in_([p.id for p in to_map]))):
                p.mapping_status = "failed"
            db.commit()
            raise

        project = db.get(PitchProject, project_id)
        transition(project, S.awaiting_confirmation)
        project.research_error = None
        take_snapshot(db, project, "Research completed", ctx.user_id)
        db.commit()
    progress(1.0, "Research completed")


@handler(RESEARCH_JOB)
def _research_job(job: JobContext) -> None:
    project_id = uuid.UUID(job.payload["project_id"])
    user_id = uuid.UUID(job.payload["user_id"]) if job.payload.get("user_id") else None
    try:
        run_research(project_id, CallContext(project_id=project_id, job_id=job.job_id, user_id=user_id), job.progress)
    except Exception as e:
        with SessionLocal() as db:
            project = db.get(PitchProject, project_id)
            if project is not None and project.status == S.researching.value:
                transition(project, S.research_failed)
                project.research_error = f"{type(e).__name__}: {e}"[:2000]
                db.commit()
        raise


def run_mapping(project_id: uuid.UUID, problem_ids: list[uuid.UUID], ctx: CallContext) -> None:
    with SessionLocal() as db:
        project = db.get(PitchProject, project_id)
        problems = list(db.scalars(select(ProblemStatement).where(
            ProblemStatement.project_id == project_id, ProblemStatement.id.in_(problem_ids))))
        if not problems:
            return
        try:
            map_problems(db, project, problems, ctx)
            db.commit()
        except Exception:
            db.rollback()
            for p in db.scalars(select(ProblemStatement).where(ProblemStatement.id.in_(problem_ids))):
                p.mapping_status = "failed"
            db.commit()
            raise


@handler(MAP_JOB)
def _map_job(job: JobContext) -> None:
    project_id = uuid.UUID(job.payload["project_id"])
    user_id = uuid.UUID(job.payload["user_id"]) if job.payload.get("user_id") else None
    run_mapping(project_id, [uuid.UUID(x) for x in job.payload["problem_ids"]],
                CallContext(project_id=project_id, job_id=job.job_id, user_id=user_id))

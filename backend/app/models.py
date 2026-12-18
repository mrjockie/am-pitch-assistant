"""Database models (Phase 1: users, KB, glossary, templates, jobs, LLM audit; Phase 2: pitch projects; Phase 3: pitch drafts; Phase 4: radar; Phase 5: win/loss, usage, feedback).

Later phases add their tables through new Alembic migrations.
"""
import enum
import uuid
from datetime import date, datetime, timezone

from pgvector.sqlalchemy import Vector
from sqlalchemy import (
    BigInteger,
    Boolean,
    Computed,
    Date,
    DateTime,
    Enum,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB, TSVECTOR
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base

EMBEDDING_DIM = 1024  # bge-m3; the hash fallback uses the same size


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Role(str, enum.Enum):
    admin = "admin"
    am = "am"
    manager = "manager"


class VersionStatus(str, enum.Enum):
    uploaded = "uploaded"
    processing = "processing"
    ready = "ready"
    failed = "failed"


class JobStatus(str, enum.Enum):
    queued = "queued"
    running = "running"
    succeeded = "succeeded"
    failed = "failed"


def _enum(e: type[enum.Enum], name: str) -> Enum:
    return Enum(e, name=name, values_callable=lambda x: [m.value for m in x])


class User(Base):
    __tablename__ = "users"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(255))
    password_hash: Mapped[str] = mapped_column(String(255))
    role: Mapped[Role] = mapped_column(_enum(Role, "user_role"))
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Toolkit(Base):
    """One product sales toolkit (logical document). Holds product-level tags."""

    __tablename__ = "toolkits"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    product_name: Mapped[str] = mapped_column(String(255), index=True)
    category: Mapped[str | None] = mapped_column(String(255))
    industries: Mapped[list[str]] = mapped_column(ARRAY(String), default=list)
    personas: Mapped[list[str]] = mapped_column(ARRAY(String), default=list)
    use_cases: Mapped[list[str]] = mapped_column(ARRAY(String), default=list)
    owner: Mapped[str | None] = mapped_column(String(255))
    tags_confirmed: Mapped[bool] = mapped_column(Boolean, default=False)
    retired: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)

    versions: Mapped[list["ToolkitVersion"]] = relationship(
        back_populates="toolkit", order_by="ToolkitVersion.version_no.desc()", cascade="all, delete-orphan"
    )


class ToolkitVersion(Base):
    """One uploaded file. A newer ready version replaces the old one for retrieval; old ones stay archived."""

    __tablename__ = "toolkit_versions"
    __table_args__ = (UniqueConstraint("toolkit_id", "version_no"),)

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    toolkit_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("toolkits.id", ondelete="CASCADE"), index=True)
    version_no: Mapped[int] = mapped_column(Integer)
    version_label: Mapped[str | None] = mapped_column(String(64))
    filename: Mapped[str] = mapped_column(String(512))
    file_path: Mapped[str] = mapped_column(String(1024))
    mime: Mapped[str] = mapped_column(String(32))  # pdf | pptx | docx | xlsx
    sha256: Mapped[str] = mapped_column(String(64))
    status: Mapped[VersionStatus] = mapped_column(_enum(VersionStatus, "version_status"), default=VersionStatus.uploaded)
    error: Mapped[str | None] = mapped_column(Text)
    is_current: Mapped[bool] = mapped_column(Boolean, default=False)
    valid_until: Mapped[date | None] = mapped_column(Date)
    language: Mapped[str | None] = mapped_column(String(8))  # detected: id | en
    page_count: Mapped[int | None] = mapped_column(Integer)
    image_count: Mapped[int | None] = mapped_column(Integer)
    suggested_tags: Mapped[dict | None] = mapped_column(JSONB)
    uploaded_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    toolkit: Mapped[Toolkit] = relationship(back_populates="versions")


class Chunk(Base):
    __tablename__ = "chunks"
    __table_args__ = (
        Index("ix_chunks_tsv", "tsv", postgresql_using="gin"),
        Index(
            "ix_chunks_embedding",
            "embedding",
            postgresql_using="hnsw",
            postgresql_with={"m": 16, "ef_construction": 64},
            postgresql_ops={"embedding": "vector_cosine_ops"},
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    toolkit_version_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("toolkit_versions.id", ondelete="CASCADE"), index=True
    )
    ordinal: Mapped[int] = mapped_column(Integer)
    text: Mapped[str] = mapped_column(Text)
    # {"kind": "page"|"slide"|"sheet"|"section", "number": int|None, "sheet": str|None, "section_title": str|None}
    location: Mapped[dict] = mapped_column(JSONB)
    embedding: Mapped[list[float]] = mapped_column(Vector(EMBEDDING_DIM))
    tsv = mapped_column(TSVECTOR, Computed("to_tsvector('simple', text)", persisted=True))


class SlideAsset(Base):
    """A slide (or PDF page) rendered as an image, for reuse in deck appendices."""

    __tablename__ = "slide_assets"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    toolkit_version_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("toolkit_versions.id", ondelete="CASCADE"), index=True
    )
    slide_no: Mapped[int] = mapped_column(Integer)
    title: Mapped[str | None] = mapped_column(String(512))
    image_path: Mapped[str | None] = mapped_column(String(1024))


class GlossaryTerm(Base):
    __tablename__ = "glossary_terms"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    term_en: Mapped[str] = mapped_column(String(255), unique=True)
    term_id: Mapped[str] = mapped_column(String(255))  # preferred Bahasa Indonesia rendering
    keep_as_is: Mapped[bool] = mapped_column(Boolean, default=False)  # e.g. "API", "credit scoring"
    notes: Mapped[str | None] = mapped_column(Text)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class DeckTemplate(Base):
    __tablename__ = "deck_templates"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(String(255))
    file_path: Mapped[str] = mapped_column(String(1024))
    layouts: Mapped[list] = mapped_column(JSONB, default=list)  # [{"index": 0, "name": "Title Slide", "placeholders": [...]}]
    is_default: Mapped[bool] = mapped_column(Boolean, default=False)
    uploaded_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Job(Base):
    __tablename__ = "jobs"
    __table_args__ = (Index("ix_jobs_status_created", "status", "created_at"),)

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    type: Mapped[str] = mapped_column(String(64))
    payload: Mapped[dict] = mapped_column(JSONB, default=dict)
    status: Mapped[JobStatus] = mapped_column(_enum(JobStatus, "job_status"), default=JobStatus.queued)
    progress: Mapped[float] = mapped_column(Float, default=0.0)  # 0..1
    message: Mapped[str | None] = mapped_column(Text)
    error: Mapped[str | None] = mapped_column(Text)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    project_id: Mapped[uuid.UUID | None] = mapped_column(index=True)  # used from Phase 2
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class LLMCall(Base):
    """Audit log of every LLM call. PII is masked before saving (see services/llm/redact.py)."""

    __tablename__ = "llm_calls"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    project_id: Mapped[uuid.UUID | None] = mapped_column(index=True)
    job_id: Mapped[uuid.UUID | None] = mapped_column(index=True)
    user_id: Mapped[uuid.UUID | None] = mapped_column()
    prompt_name: Mapped[str] = mapped_column(String(128))
    prompt_version: Mapped[str] = mapped_column(String(32))
    model: Mapped[str] = mapped_column(String(64))
    request_redacted: Mapped[dict] = mapped_column(JSONB)
    response_redacted: Mapped[dict | None] = mapped_column(JSONB)
    status: Mapped[str] = mapped_column(String(32))  # ok | error | refusal
    error: Mapped[str | None] = mapped_column(Text)
    tokens_in: Mapped[int | None] = mapped_column(Integer)
    tokens_out: Mapped[int | None] = mapped_column(Integer)
    latency_ms: Mapped[int | None] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)


# =====================================================================================  Phase 2
class ProjectStatus(str, enum.Enum):
    """Pitch project workflow. Transitions are enforced in services/projects/workflow.py."""

    draft = "draft"
    researching = "researching"
    research_failed = "research_failed"
    awaiting_confirmation = "awaiting_confirmation"
    confirmed = "confirmed"


class PitchProject(Base):
    __tablename__ = "pitch_projects"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    owner_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), index=True)
    client_name: Mapped[str] = mapped_column(String(255))
    client_name_norm: Mapped[str] = mapped_column(String(255), index=True)
    industry: Mapped[str | None] = mapped_column(String(128))
    persona: Mapped[str | None] = mapped_column(String(255))  # job title of the person being met
    meeting_notes: Mapped[str | None] = mapped_column(Text)
    meeting_date: Mapped[date | None] = mapped_column(Date)
    output_language: Mapped[str] = mapped_column(String(2), default="id")  # id | en
    pitch_length: Mapped[int] = mapped_column(Integer, default=30)  # minutes: 15 | 30 | 45
    status: Mapped[str] = mapped_column(String(32), default=ProjectStatus.draft.value, index=True)
    # {"client_overview", "client_industry", "industry_context": [...], "unknowns": [...], "dropped": [...],
    #  "prior_feedback_used": int, "researched_at": iso}
    research: Mapped[dict | None] = mapped_column(JSONB)
    research_error: Mapped[str | None] = mapped_column(Text)
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Phase 5: win/loss. outcome: open | pitched | won | lost | no_decision. Internal only, never client-facing.
    outcome: Mapped[str] = mapped_column(String(16), default="open", server_default="open", index=True)
    outcome_reason: Mapped[str | None] = mapped_column(String(32))  # see services/learning.py::OUTCOME_REASONS
    outcome_note: Mapped[str | None] = mapped_column(Text)
    outcome_competitor: Mapped[str | None] = mapped_column(String(255))
    deal_value_idr: Mapped[int | None] = mapped_column(BigInteger)
    pitched_at: Mapped[date | None] = mapped_column(Date)
    outcome_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    outcome_products: Mapped[list | None] = mapped_column(JSONB)  # product names in the pitch when the outcome was set
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)

    problems: Mapped[list["ProblemStatement"]] = relationship(
        back_populates="project", order_by="ProblemStatement.rank", cascade="all, delete-orphan"
    )
    sources: Mapped[list["ResearchSource"]] = relationship(
        back_populates="project", order_by="ResearchSource.ordinal", cascade="all, delete-orphan"
    )


class ResearchSource(Base):
    """An external page returned by web search during research. Every external fact must cite one."""

    __tablename__ = "research_sources"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("pitch_projects.id", ondelete="CASCADE"), index=True)
    ordinal: Mapped[int] = mapped_column(Integer)
    url: Mapped[str] = mapped_column(Text)
    title: Mapped[str | None] = mapped_column(Text)
    publisher: Mapped[str | None] = mapped_column(String(255))
    page_age: Mapped[str | None] = mapped_column(String(64))  # as reported by the search engine
    retrieved_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    project: Mapped[PitchProject] = relationship(back_populates="sources")


class ProblemStatement(Base):
    __tablename__ = "problem_statements"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("pitch_projects.id", ondelete="CASCADE"), index=True)
    statement: Mapped[str] = mapped_column(Text)
    original_statement: Mapped[str | None] = mapped_column(Text)  # set when the AM edits the wording
    evidence: Mapped[str | None] = mapped_column(Text)
    source_ids: Mapped[list[uuid.UUID]] = mapped_column(ARRAY(Uuid), default=list)
    category: Mapped[str] = mapped_column(String(32))  # client_specific | industry_wide
    persona_relevance: Mapped[str | None] = mapped_column(Text)
    confidence: Mapped[str] = mapped_column(String(8))  # high | medium | low
    origin: Mapped[str] = mapped_column(String(8))  # ai | am
    decision: Mapped[str] = mapped_column(String(16), default="pending")  # pending | relevant | served | not_relevant
    served_by: Mapped[str | None] = mapped_column(String(16))  # telkomsel | competitor
    competitor_name: Mapped[str | None] = mapped_column(String(255))  # INTERNAL: never on client-facing output
    decision_reason: Mapped[str | None] = mapped_column(Text)  # INTERNAL
    rank: Mapped[int] = mapped_column(Integer, default=0)
    mapping_status: Mapped[str] = mapped_column(String(16), default="pending")  # pending | mapping | done | failed
    gap_note: Mapped[str | None] = mapped_column(Text)  # set when no product in the KB fits
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)

    project: Mapped[PitchProject] = relationship(back_populates="problems")
    mappings: Mapped[list["SolutionMapping"]] = relationship(
        back_populates="problem", order_by="SolutionMapping.created_at", cascade="all, delete-orphan"
    )


class SolutionMapping(Base):
    """A product from the knowledge base mapped to one problem, with toolkit citations."""

    __tablename__ = "solution_mappings"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    problem_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("problem_statements.id", ondelete="CASCADE"), index=True)
    toolkit_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("toolkits.id"))
    product_name: Mapped[str] = mapped_column(String(255))
    rationale: Mapped[str | None] = mapped_column(Text)
    fit: Mapped[str] = mapped_column(String(8), default="strong")  # strong | partial
    # Snapshot of each cited chunk, so the citation survives later toolkit versions:
    # [{"chunk_id", "toolkit_version_id", "version_no", "filename", "location", "label", "excerpt"}]
    citations: Mapped[list] = mapped_column(JSONB, default=list)
    origin: Mapped[str] = mapped_column(String(8), default="ai")  # ai | am
    selected: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    problem: Mapped[ProblemStatement] = relationship(back_populates="mappings")


class ProjectSnapshot(Base):
    """Full project state at a point in time (version history)."""

    __tablename__ = "project_snapshots"
    __table_args__ = (UniqueConstraint("project_id", "version_no"),)

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("pitch_projects.id", ondelete="CASCADE"), index=True)
    version_no: Mapped[int] = mapped_column(Integer)
    reason: Mapped[str] = mapped_column(String(255))
    state: Mapped[dict] = mapped_column(JSONB)
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class ClientFeedback(Base):
    """'Already served' / 'Not relevant' decisions, reused to make later research smarter."""

    __tablename__ = "client_feedback"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("pitch_projects.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    client_name_norm: Mapped[str] = mapped_column(String(255), index=True)
    industry: Mapped[str | None] = mapped_column(String(128), index=True)
    statement: Mapped[str] = mapped_column(Text)
    decision: Mapped[str] = mapped_column(String(16))  # served | not_relevant
    served_by: Mapped[str | None] = mapped_column(String(16))
    competitor_name: Mapped[str | None] = mapped_column(String(255))
    reason: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


# =====================================================================================  Phase 3
class PitchDraft(Base):
    """One version of the generated pitch: integrated solution + deck content + script.

    Content is stored as validated JSON; PPTX / DOCX / PDF files are rendered from it on download, so manual
    edits and single-slide regeneration only create a new version, never stale files. The newest version is current.
    """

    __tablename__ = "pitch_drafts"
    __table_args__ = (UniqueConstraint("project_id", "version_no"),)

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("pitch_projects.id", ondelete="CASCADE"), index=True)
    version_no: Mapped[int] = mapped_column(Integer)
    language: Mapped[str] = mapped_column(String(2))  # id | en
    reason: Mapped[str] = mapped_column(String(255))
    solution: Mapped[dict] = mapped_column(JSONB)
    slides: Mapped[list] = mapped_column(JSONB)  # main slides then appendix, see services/pitch/schemas.py
    script: Mapped[dict] = mapped_column(JSONB)
    # Passage pool the draft may cite: {"P1": {chunk_id, toolkit_id, product_name, label, excerpt, ...}}
    passages: Mapped[dict] = mapped_column(JSONB, default=dict)
    warnings: Mapped[list] = mapped_column(JSONB, default=list)
    template_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("deck_templates.id", ondelete="SET NULL"))
    based_on_confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    prompt_versions: Mapped[dict | None] = mapped_column(JSONB)  # {prompt name: version} used for this version
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


# =====================================================================================  Phase 4
class RadarSearch(Base):
    """A saved opportunity search: watch one client, or discover organisations by keywords/industry."""

    __tablename__ = "radar_searches"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    owner_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), index=True)
    name: Mapped[str] = mapped_column(String(255))
    mode: Mapped[str] = mapped_column(String(16))  # client | discovery
    client_name: Mapped[str | None] = mapped_column(String(255))
    keywords: Mapped[str | None] = mapped_column(Text)
    industry: Mapped[str | None] = mapped_column(String(128))
    signal_types: Mapped[list[str]] = mapped_column(ARRAY(String), default=list)  # empty = all
    schedule: Mapped[str] = mapped_column(String(16), default="off")  # off | daily | weekly
    alert_min_score: Mapped[int] = mapped_column(Integer, default=60)
    next_run_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), index=True)
    last_run_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_run_summary: Mapped[dict | None] = mapped_column(JSONB)  # {"found", "new", "dropped": [...], "error"}
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class RadarSignal(Base):
    """One public signal (tender, news, regulation, …) found by a search, scored against our products."""

    __tablename__ = "radar_signals"
    __table_args__ = (UniqueConstraint("search_id", "url_hash"),)

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    search_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("radar_searches.id", ondelete="CASCADE"), index=True)
    url: Mapped[str] = mapped_column(Text)
    url_hash: Mapped[str] = mapped_column(String(64))
    source_title: Mapped[str | None] = mapped_column(Text)
    publisher: Mapped[str | None] = mapped_column(String(255))
    connector: Mapped[str] = mapped_column(String(32))  # web_search | offline_demo | …
    signal_type: Mapped[str] = mapped_column(String(32))  # tender | regulation | expansion | digital_initiative | news | hiring
    organization: Mapped[str | None] = mapped_column(String(255))
    title: Mapped[str] = mapped_column(Text)
    summary: Mapped[str | None] = mapped_column(Text)
    published_date: Mapped[date | None] = mapped_column(Date)
    deadline: Mapped[date | None] = mapped_column(Date)
    value_text: Mapped[str | None] = mapped_column(String(255))
    retrieved_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    score: Mapped[int] = mapped_column(Integer, default=0, index=True)
    score_breakdown: Mapped[dict] = mapped_column(JSONB, default=dict)
    # [{"toolkit_id", "product_name", "fit", "rationale", "citations": [...]}]
    products: Mapped[list] = mapped_column(JSONB, default=list)
    status: Mapped[str] = mapped_column(String(16), default="new", index=True)  # new | saved | dismissed | converted
    project_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("pitch_projects.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Notification(Base):
    """In-app alert (Phase 4: new high-scoring radar signals)."""

    __tablename__ = "notifications"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(32))
    title: Mapped[str] = mapped_column(String(512))
    body: Mapped[str | None] = mapped_column(Text)
    link: Mapped[str | None] = mapped_column(String(512))
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class UsageEvent(Base):
    """Phase 5 usage analytics. Stores ids and counts only: no client text, prompts or personal data."""

    __tablename__ = "usage_events"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), index=True)
    event: Mapped[str] = mapped_column(String(48), index=True)
    project_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("pitch_projects.id", ondelete="SET NULL"))
    meta: Mapped[dict] = mapped_column(JSONB, default=dict)  # small enums only, e.g. {"format": "pptx"}
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)


class OutputFeedback(Base):
    """An AM's rating of a generated output, tied to the prompt versions that produced it (quality review)."""

    __tablename__ = "output_feedback"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("pitch_projects.id", ondelete="CASCADE"), index=True)
    draft_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("pitch_drafts.id", ondelete="SET NULL"))
    target: Mapped[str] = mapped_column(String(16))  # research | solution | deck | script
    rating: Mapped[int] = mapped_column(Integer)  # 1 = useful, -1 = not useful
    comment: Mapped[str | None] = mapped_column(Text)
    prompt_versions: Mapped[dict] = mapped_column(JSONB, default=dict)
    user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

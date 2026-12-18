"""API request/response schemas."""
from __future__ import annotations

import uuid
from datetime import date, datetime

from pydantic import BaseModel, ConfigDict, Field

from app.models import JobStatus, Role, VersionStatus


class ORM(BaseModel):
    model_config = ConfigDict(from_attributes=True)


# ---------- auth / users
class LoginIn(BaseModel):
    email: str
    password: str


class PasswordChangeIn(BaseModel):
    current_password: str
    new_password: str = Field(min_length=8, max_length=128)


class UserOut(ORM):
    id: uuid.UUID
    email: str
    name: str
    role: Role
    active: bool
    created_at: datetime


class UserCreate(BaseModel):
    email: str = Field(pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
    name: str = Field(min_length=1)
    password: str = Field(min_length=8)
    role: Role


class UserUpdate(BaseModel):
    name: str | None = None
    role: Role | None = None
    active: bool | None = None
    password: str | None = Field(default=None, min_length=8)


# ---------- toolkits
class VersionOut(ORM):
    id: uuid.UUID
    version_no: int
    version_label: str | None
    filename: str
    mime: str
    status: VersionStatus
    error: str | None
    is_current: bool
    valid_until: date | None
    language: str | None
    page_count: int | None
    image_count: int | None
    suggested_tags: dict | None
    created_at: datetime
    archived_at: datetime | None
    chunk_count: int = 0
    expired: bool = False


class ToolkitOut(ORM):
    id: uuid.UUID
    product_name: str
    category: str | None
    industries: list[str]
    personas: list[str]
    use_cases: list[str]
    owner: str | None
    tags_confirmed: bool
    retired: bool
    created_at: datetime
    updated_at: datetime
    current_version: VersionOut | None = None
    latest_version: VersionOut | None = None
    searchable: bool = False


class ToolkitDetail(ToolkitOut):
    versions: list[VersionOut] = []


class ToolkitUpdate(BaseModel):
    product_name: str | None = None
    category: str | None = None
    industries: list[str] | None = None
    personas: list[str] | None = None
    use_cases: list[str] | None = None
    owner: str | None = None
    tags_confirmed: bool | None = None
    retired: bool | None = None


class VersionUpdate(BaseModel):
    version_label: str | None = None
    valid_until: date | None = None
    clear_valid_until: bool = False


class UploadOut(BaseModel):
    toolkit_id: uuid.UUID
    version_id: uuid.UUID
    job_id: uuid.UUID


class ChunkOut(BaseModel):
    id: uuid.UUID
    ordinal: int
    text: str
    location: dict


class SlideOut(ORM):
    id: uuid.UUID
    slide_no: int
    title: str | None
    has_image: bool


# ---------- search / ask
class SearchIn(BaseModel):
    query: str = Field(min_length=1, max_length=2000)
    toolkit_ids: list[uuid.UUID] | None = None
    industries: list[str] | None = None
    k: int = Field(default=8, ge=1, le=30)


class HitOut(BaseModel):
    chunk_id: uuid.UUID
    text: str
    location: dict
    toolkit_id: uuid.UUID
    product_name: str
    toolkit_version_id: uuid.UUID
    version_no: int
    filename: str
    score: float
    vector_rank: int | None
    text_rank: int | None
    citation: str


class AskOut(BaseModel):
    answer_found: bool
    answer: str
    citations: list[HitOut]
    passages: list[HitOut]
    dropped_citations: list[str]


# ---------- glossary
class GlossaryIn(BaseModel):
    term_en: str = Field(min_length=1)
    term_id: str = ""
    keep_as_is: bool = False
    notes: str | None = None


class GlossaryOut(ORM):
    id: uuid.UUID
    term_en: str
    term_id: str
    keep_as_is: bool
    notes: str | None
    updated_at: datetime


# ---------- templates
class TemplateOut(ORM):
    id: uuid.UUID
    name: str
    layouts: list
    is_default: bool
    created_at: datetime


# ---------- jobs / audit
class JobOut(ORM):
    id: uuid.UUID
    type: str
    status: JobStatus
    progress: float
    message: str | None
    error: str | None
    payload: dict
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None


class LLMCallOut(ORM):
    id: uuid.UUID
    project_id: uuid.UUID | None
    job_id: uuid.UUID | None
    prompt_name: str
    prompt_version: str
    model: str
    status: str
    error: str | None
    tokens_in: int | None
    tokens_out: int | None
    latency_ms: int | None
    created_at: datetime


class LLMCallDetail(LLMCallOut):
    request_redacted: dict
    response_redacted: dict | None


# ---------- pitch projects (Phase 2)
_TEXT = Field(min_length=3, max_length=2000)


class ProjectCreate(BaseModel):
    client_name: str = Field(min_length=2, max_length=255)
    industry: str | None = Field(default=None, max_length=128)
    persona: str | None = Field(default=None, max_length=255)
    meeting_notes: str | None = Field(default=None, max_length=10000)
    meeting_date: date | None = None
    output_language: str = Field(default="id", pattern="^(id|en)$")
    pitch_length: int = Field(default=30)
    known_problems: list[str] = Field(default_factory=list, max_length=20)
    start_research: bool = True


class ProjectUpdate(BaseModel):
    client_name: str | None = Field(default=None, min_length=2, max_length=255)
    industry: str | None = Field(default=None, max_length=128)
    persona: str | None = Field(default=None, max_length=255)
    meeting_notes: str | None = Field(default=None, max_length=10000)
    meeting_date: date | None = None
    output_language: str | None = Field(default=None, pattern="^(id|en)$")
    pitch_length: int | None = None


class SourceOut(ORM):
    id: uuid.UUID
    ordinal: int
    url: str
    title: str | None
    publisher: str | None
    page_age: str | None
    retrieved_at: datetime


class MappingOut(ORM):
    id: uuid.UUID
    toolkit_id: uuid.UUID
    product_name: str
    rationale: str | None
    fit: str
    citations: list[dict]
    origin: str
    selected: bool


class ProblemOut(ORM):
    id: uuid.UUID
    statement: str
    original_statement: str | None
    evidence: str | None
    source_ids: list[uuid.UUID]
    category: str
    persona_relevance: str | None
    confidence: str
    origin: str
    decision: str
    served_by: str | None
    competitor_name: str | None
    decision_reason: str | None
    rank: int
    mapping_status: str
    gap_note: str | None
    mappings: list[MappingOut]


class ProjectOut(ORM):
    id: uuid.UUID
    owner_id: uuid.UUID
    owner_name: str | None = None
    client_name: str
    industry: str | None
    persona: str | None
    meeting_date: date | None
    output_language: str
    pitch_length: int
    status: str
    created_at: datetime
    updated_at: datetime
    confirmed_at: datetime | None
    problem_count: int = 0
    outcome: str = "open"
    outcome_reason: str | None = None
    deal_value_idr: int | None = None
    pitched_at: date | None = None
    outcome_at: datetime | None = None


class ProjectDetail(ProjectOut):
    outcome_note: str | None = None
    outcome_competitor: str | None = None
    outcome_products: list[str] | None = None
    meeting_notes: str | None
    research: dict | None
    research_error: str | None
    problems: list[ProblemOut]
    sources: list[SourceOut]
    blockers: list[str] = Field(default_factory=list)
    job: JobOut | None = None
    can_edit: bool = False


class ProblemCreate(BaseModel):
    statement: str = _TEXT
    evidence: str | None = Field(default=None, max_length=2000)


class ProblemUpdate(BaseModel):
    statement: str | None = Field(default=None, min_length=3, max_length=2000)
    decision: str | None = Field(default=None, pattern="^(pending|relevant|served|not_relevant)$")
    served_by: str | None = Field(default=None, pattern="^(telkomsel|competitor)$")
    competitor_name: str | None = Field(default=None, max_length=255)
    reason: str | None = Field(default=None, max_length=2000)


class ReorderIn(BaseModel):
    order: list[uuid.UUID]


class MappingCreate(BaseModel):
    toolkit_id: uuid.UUID
    rationale: str | None = Field(default=None, max_length=2000)


class MappingUpdate(BaseModel):
    selected: bool | None = None
    rationale: str | None = Field(default=None, max_length=2000)


class SnapshotOut(ORM):
    id: uuid.UUID
    version_no: int
    reason: str
    created_at: datetime
    created_by: uuid.UUID | None


# ---------- pitch drafts (Phase 3)
class DraftGenerateIn(BaseModel):
    language: str | None = Field(default=None, pattern="^(id|en)$")


class DraftSummary(ORM):
    id: uuid.UUID
    version_no: int
    language: str
    reason: str
    created_at: datetime
    warning_count: int = 0


class DraftDetail(DraftSummary):
    solution: dict
    slides: list[dict]
    script: dict
    warnings: list[str]
    passages: dict
    sources: dict = Field(default_factory=dict)
    problems: list[dict] = Field(default_factory=list)
    outdated: bool = False
    template_name: str | None = None
    is_current: bool = True


class SlideEditIn(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=300)
    subtitle: str | None = Field(default=None, max_length=300)
    bullets: list[str] | None = Field(default=None, max_length=8)
    notes: str | None = Field(default=None, max_length=4000)
    talk_track: str | None = Field(default=None, max_length=8000)


class RegenerateIn(BaseModel):
    instruction: str = Field(default="", max_length=1000)


class TranslateIn(BaseModel):
    language: str = Field(pattern="^(id|en)$")


# ---------- Phase 4: opportunity radar
class RadarSearchIn(BaseModel):
    name: str | None = Field(default=None, max_length=255)
    mode: str = Field(default="client", pattern="^(client|discovery)$")
    client_name: str | None = Field(default=None, max_length=255)
    keywords: str | None = Field(default=None, max_length=1000)
    industry: str | None = Field(default=None, max_length=128)
    signal_types: list[str] = Field(default_factory=list)
    schedule: str = Field(default="weekly", pattern="^(off|daily|weekly)$")
    alert_min_score: int = Field(default=60, ge=0, le=100)
    run_now: bool = True


class RadarSearchUpdate(BaseModel):
    name: str | None = Field(default=None, max_length=255)
    client_name: str | None = Field(default=None, max_length=255)
    keywords: str | None = Field(default=None, max_length=1000)
    industry: str | None = Field(default=None, max_length=128)
    signal_types: list[str] | None = None
    schedule: str | None = Field(default=None, pattern="^(off|daily|weekly)$")
    alert_min_score: int | None = Field(default=None, ge=0, le=100)


class RadarSearchOut(ORM):
    id: uuid.UUID
    owner_id: uuid.UUID
    owner_name: str | None = None
    name: str
    mode: str
    client_name: str | None
    keywords: str | None
    industry: str | None
    signal_types: list[str]
    schedule: str
    alert_min_score: int
    next_run_at: datetime | None
    last_run_at: datetime | None
    last_run_summary: dict | None
    created_at: datetime
    signal_count: int = 0
    new_count: int = 0
    top_score: int | None = None
    can_edit: bool = False
    job: JobOut | None = None


class RadarSignalOut(ORM):
    id: uuid.UUID
    search_id: uuid.UUID
    url: str
    source_title: str | None
    publisher: str | None
    connector: str
    signal_type: str
    organization: str | None
    title: str
    summary: str | None
    published_date: date | None
    deadline: date | None
    value_text: str | None
    retrieved_at: datetime
    score: int
    score_breakdown: dict
    products: list
    status: str
    project_id: uuid.UUID | None
    created_at: datetime


class SignalUpdate(BaseModel):
    status: str = Field(pattern="^(new|saved|dismissed)$")


class SignalConvertIn(BaseModel):
    client_name: str | None = Field(default=None, max_length=255)
    persona: str | None = Field(default=None, max_length=255)
    start_research: bool = True


class NotificationOut(ORM):
    id: uuid.UUID
    kind: str
    title: str
    body: str | None
    link: str | None
    read_at: datetime | None
    created_at: datetime


class NotificationsRead(BaseModel):
    ids: list[uuid.UUID] = Field(default_factory=list)  # empty = mark all as read


# ---------- Phase 5: learning & management
class OutcomeIn(BaseModel):
    outcome: str = Field(pattern="^(open|pitched|won|lost|no_decision)$")
    reason: str | None = Field(default=None, max_length=32)
    note: str | None = Field(default=None, max_length=2000)
    competitor: str | None = Field(default=None, max_length=255)
    deal_value_idr: int | None = Field(default=None, ge=0)
    pitched_at: date | None = None


class FeedbackIn(BaseModel):
    target: str = Field(pattern="^(research|solution|deck|script)$")
    rating: int = Field(description="1 = useful, -1 = not useful")
    comment: str | None = Field(default=None, max_length=2000)
    draft_id: uuid.UUID | None = None


class FeedbackOut(ORM):
    id: uuid.UUID
    project_id: uuid.UUID
    draft_id: uuid.UUID | None
    target: str
    rating: int
    comment: str | None
    prompt_versions: dict
    user_id: uuid.UUID | None
    created_at: datetime

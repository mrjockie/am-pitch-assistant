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

"""Toolkit ingestion: upload -> parse -> chunk -> embed -> thumbnails -> tag suggestion -> publish.

Publishing rule: when a new version finishes successfully it becomes the current version and the previous
one is archived (kept for history, excluded from retrieval). If processing fails, the old version stays current.
"""
from __future__ import annotations

import logging
import uuid
from datetime import date, datetime, timezone
from pathlib import Path

from sqlalchemy import delete, func, select, update
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import SessionLocal
from app.models import Chunk, SlideAsset, Toolkit, ToolkitVersion, VersionStatus
from app.services import storage
from app.services.embeddings import get_embedder
from app.services.ingest import thumbnails
from app.services.ingest.chunking import chunk_sections
from app.services.ingest.parsers import detect_language, file_kind, parse
from app.services.llm.client import CallContext, get_llm
from app.services.llm.schemas import TagSuggestion
from app.worker.queue import JobContext, enqueue, handler

log = logging.getLogger(__name__)
JOB_TYPE = "ingest_toolkit_version"


def create_upload(
    db: Session,
    *,
    filename: str,
    data: bytes,
    uploaded_by: uuid.UUID | None,
    toolkit_id: uuid.UUID | None = None,
    product_name: str | None = None,
    version_label: str | None = None,
    valid_until: date | None = None,
    owner: str | None = None,
) -> tuple[Toolkit, ToolkitVersion, uuid.UUID]:
    """Store the file, create the toolkit (or a new version of an existing one) and queue ingestion."""
    kind = file_kind(filename)
    if toolkit_id:
        toolkit = db.get(Toolkit, toolkit_id)
        if toolkit is None:
            raise LookupError("Toolkit not found")
        if valid_until is None:
            # A new version keeps the current version's expiry unless the admin gives a new date.
            valid_until = db.scalar(
                select(ToolkitVersion.valid_until).where(
                    ToolkitVersion.toolkit_id == toolkit.id, ToolkitVersion.is_current.is_(True)
                )
            )
    else:
        toolkit = Toolkit(product_name=(product_name or Path(filename).stem).strip(), owner=owner)
        db.add(toolkit)
        db.flush()
    next_no = (db.scalar(select(func.max(ToolkitVersion.version_no)).where(ToolkitVersion.toolkit_id == toolkit.id)) or 0) + 1
    safe = storage.safe_filename(filename)
    key = storage.put_bytes(f"toolkits/{toolkit.id}/v{next_no}/{safe}", data)
    version = ToolkitVersion(
        toolkit_id=toolkit.id, version_no=next_no, version_label=version_label or f"v{next_no}", filename=filename,
        file_path=key, mime=kind, sha256=storage.sha256(data), status=VersionStatus.uploaded,
        valid_until=valid_until, uploaded_by=uploaded_by,
    )
    db.add(version)
    db.flush()
    job = enqueue(db, JOB_TYPE, {"toolkit_version_id": str(version.id)}, created_by=uploaded_by)
    db.commit()
    return toolkit, version, job.id


def _embed_text(product: str, location: dict, text: str) -> str:
    title = location.get("section_title") or ""
    return f"Product: {product}\nSection: {title}\n\n{text}"


def ingest_version(version_id: uuid.UUID, progress=lambda f, m=None: None, job_id: uuid.UUID | None = None) -> None:
    s = get_settings()
    with SessionLocal() as db:
        version = db.get(ToolkitVersion, version_id)
        if version is None:
            raise LookupError(f"Toolkit version {version_id} not found")
        toolkit = db.get(Toolkit, version.toolkit_id)
        version.status = VersionStatus.processing
        version.error = None
        db.commit()
        product = toolkit.product_name
        key, kind, filename = version.file_path, version.mime, version.filename

    try:
        progress(0.05, "Reading file")
        data = storage.read_bytes(key)
        parsed = parse(data, kind)
        if not parsed.sections:
            raise ValueError("No text could be extracted. Is the file a scanned image? OCR is not supported yet.")

        progress(0.2, f"Chunking {len(parsed.sections)} sections")
        drafts = chunk_sections(parsed.sections, s.chunk_target_chars, s.chunk_overlap_chars)

        progress(0.3, f"Embedding {len(drafts)} chunks")
        vectors = get_embedder().embed([_embed_text(product, d.location, d.text) for d in drafts])

        with SessionLocal() as db:
            db.execute(delete(Chunk).where(Chunk.toolkit_version_id == version_id))
            for i, (d, vec) in enumerate(zip(drafts, vectors)):
                db.add(Chunk(toolkit_version_id=version_id, ordinal=i, text=d.text, location=d.location, embedding=vec))
            db.commit()

        progress(0.6, "Rendering slide images")
        _store_thumbnails(version_id, toolkit_id=version.toolkit_id, kind=kind, data=data, parsed=parsed)

        progress(0.8, "Suggesting tags")
        suggestion: dict
        try:
            excerpt = parsed.full_text[:12000]
            tags = get_llm().structured(
                "tag_suggestion", TagSuggestion, CallContext(job_id=job_id), filename=filename, excerpt=excerpt
            )
            suggestion = tags.model_dump()
        except Exception as e:  # tag suggestion is a convenience; never block ingestion on it
            log.warning("Tag suggestion failed for %s: %s", version_id, e)
            suggestion = {"error": f"Tag suggestion unavailable: {type(e).__name__}"}

        progress(0.95, "Publishing")
        with SessionLocal() as db:
            version = db.get(ToolkitVersion, version_id)
            toolkit = db.get(Toolkit, version.toolkit_id)
            version.suggested_tags = suggestion
            version.page_count = parsed.page_count
            version.image_count = parsed.image_count
            version.language = suggestion.get("language") or detect_language(parsed.full_text)
            # Pre-fill empty tags so filters work immediately; the admin still confirms.
            if not toolkit.tags_confirmed:
                for field in ("industries", "personas", "use_cases"):
                    if not getattr(toolkit, field) and suggestion.get(field):
                        setattr(toolkit, field, suggestion[field])
                if not toolkit.category and suggestion.get("category"):
                    toolkit.category = suggestion["category"]
            now = datetime.now(timezone.utc)
            db.execute(
                update(ToolkitVersion)
                .where(ToolkitVersion.toolkit_id == toolkit.id, ToolkitVersion.id != version_id,
                       ToolkitVersion.is_current.is_(True))
                .values(is_current=False, archived_at=now)
            )
            version.is_current = True
            version.archived_at = None
            version.status = VersionStatus.ready
            db.commit()
    except Exception as e:
        with SessionLocal() as db:
            version = db.get(ToolkitVersion, version_id)
            version.status = VersionStatus.failed
            version.error = f"{type(e).__name__}: {e}"[:2000]
            db.commit()
        raise


def _store_thumbnails(version_id: uuid.UUID, *, toolkit_id: uuid.UUID, kind: str, data: bytes, parsed) -> None:
    titles = {sec.number: sec.title for sec in parsed.sections if sec.kind in ("slide", "page")}
    images: list[bytes] = []
    if get_settings().render_slide_thumbnails:
        try:
            if kind == "pptx":
                pdf = thumbnails.pptx_to_pdf(data)
                images = thumbnails.render_pdf_pages(pdf) if pdf else []
            elif kind == "pdf":
                images = thumbnails.render_pdf_pages(data)
        except Exception as e:
            log.warning("Thumbnail rendering failed: %s", e)
            images = []
    with SessionLocal() as db:
        db.execute(delete(SlideAsset).where(SlideAsset.toolkit_version_id == version_id))
        if kind in ("pptx", "pdf"):
            count = max(len(images), parsed.page_count if kind == "pptx" else 0)
            for i in range(count):
                n = i + 1
                path = None
                if i < len(images):
                    path = storage.put_bytes(f"toolkits/{toolkit_id}/assets/{version_id}/slide-{n:03d}.png", images[i])
                db.add(SlideAsset(toolkit_version_id=version_id, slide_no=n, title=titles.get(n), image_path=path))
        db.commit()


@handler(JOB_TYPE)
def _ingest_job(ctx: JobContext) -> None:
    ingest_version(uuid.UUID(ctx.payload["toolkit_version_id"]), progress=ctx.progress, job_id=ctx.job_id)

import uuid
from datetime import date

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.config import get_settings
from app.db import get_db
from app.models import Chunk, SlideAsset, Toolkit, ToolkitVersion, User, VersionStatus
from app.schemas import (
    ChunkOut,
    SlideOut,
    ToolkitDetail,
    ToolkitOut,
    ToolkitUpdate,
    UploadOut,
    VersionOut,
    VersionUpdate,
)
from app.security import require_admin, require_any
from app.services import storage
from app.services.ingest.parsers import UnsupportedFileType
from app.services.ingest.pipeline import JOB_TYPE, create_upload
from app.worker.queue import enqueue

router = APIRouter(prefix="/api/toolkits", tags=["toolkits"])

_MIME = {
    "pdf": "application/pdf",
    "pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
}


def _clean_tags(values: list[str] | None) -> list[str] | None:
    if values is None:
        return None
    out: list[str] = []
    for v in values:
        v = v.strip()
        if v and v.lower() not in {x.lower() for x in out}:
            out.append(v)
    return out


def _version_out(v: ToolkitVersion, chunk_counts: dict) -> VersionOut:
    out = VersionOut.model_validate(v)
    out.chunk_count = chunk_counts.get(v.id, 0)
    out.expired = bool(v.valid_until and v.valid_until < date.today())
    return out


def _toolkit_out(t: Toolkit, chunk_counts: dict, detail: bool = False) -> ToolkitOut:
    base = ToolkitOut.model_validate(t)
    out = ToolkitDetail(**base.model_dump()) if detail else base
    versions = [_version_out(v, chunk_counts) for v in t.versions]
    out.current_version = next((v for v in versions if v.is_current), None)
    out.latest_version = versions[0] if versions else None
    cv = out.current_version
    out.searchable = bool(cv and cv.status == VersionStatus.ready and not cv.expired and not t.retired)
    if detail:
        out.versions = versions
    return out


def _chunk_counts(db: Session, version_ids: list[uuid.UUID]) -> dict:
    if not version_ids:
        return {}
    rows = db.execute(
        select(Chunk.toolkit_version_id, func.count()).where(Chunk.toolkit_version_id.in_(version_ids))
        .group_by(Chunk.toolkit_version_id)
    ).all()
    return dict(rows)


@router.get("", response_model=list[ToolkitOut])
def list_toolkits(include_retired: bool = False, db: Session = Depends(get_db), _: User = Depends(require_any)):
    q = select(Toolkit).options(selectinload(Toolkit.versions)).order_by(Toolkit.product_name)
    if not include_retired:
        q = q.where(Toolkit.retired.is_(False))
    toolkits = db.scalars(q).all()
    counts = _chunk_counts(db, [v.id for t in toolkits for v in t.versions])
    return [_toolkit_out(t, counts) for t in toolkits]


@router.post("/upload", response_model=UploadOut, status_code=202)
async def upload_toolkit(
    file: UploadFile = File(...),
    product_name: str | None = Form(None),
    toolkit_id: uuid.UUID | None = Form(None),
    version_label: str | None = Form(None),
    valid_until: date | None = Form(None),
    owner: str | None = Form(None),
    db: Session = Depends(get_db),
    admin: User = Depends(require_admin),
):
    data = await file.read()
    max_bytes = get_settings().max_upload_mb * 1024 * 1024
    if len(data) > max_bytes:
        raise HTTPException(413, f"File is larger than {get_settings().max_upload_mb} MB")
    if not data:
        raise HTTPException(400, "The file is empty")
    try:
        toolkit, version, job_id = create_upload(
            db, filename=file.filename or "upload", data=data, uploaded_by=admin.id, toolkit_id=toolkit_id,
            product_name=product_name, version_label=version_label, valid_until=valid_until, owner=owner,
        )
    except UnsupportedFileType as e:
        raise HTTPException(400, str(e))
    except LookupError as e:
        raise HTTPException(404, str(e))
    return UploadOut(toolkit_id=toolkit.id, version_id=version.id, job_id=job_id)


@router.get("/{toolkit_id}", response_model=ToolkitDetail)
def get_toolkit(toolkit_id: uuid.UUID, db: Session = Depends(get_db), _: User = Depends(require_any)):
    t = db.scalar(select(Toolkit).options(selectinload(Toolkit.versions)).where(Toolkit.id == toolkit_id))
    if t is None:
        raise HTTPException(404, "Toolkit not found")
    return _toolkit_out(t, _chunk_counts(db, [v.id for v in t.versions]), detail=True)


@router.patch("/{toolkit_id}", response_model=ToolkitDetail)
def update_toolkit(toolkit_id: uuid.UUID, body: ToolkitUpdate, db: Session = Depends(get_db), _: User = Depends(require_admin)):
    t = db.scalar(select(Toolkit).options(selectinload(Toolkit.versions)).where(Toolkit.id == toolkit_id))
    if t is None:
        raise HTTPException(404, "Toolkit not found")
    data = body.model_dump(exclude_unset=True)
    for field in ("industries", "personas", "use_cases"):
        if field in data:
            data[field] = _clean_tags(data[field]) or []
    if "product_name" in data and not (data["product_name"] or "").strip():
        raise HTTPException(400, "Product name cannot be empty")
    for k, v in data.items():
        setattr(t, k, v.strip() if isinstance(v, str) else v)
    db.commit()
    db.refresh(t)
    return _toolkit_out(t, _chunk_counts(db, [v.id for v in t.versions]), detail=True)


def _get_version(db: Session, version_id: uuid.UUID) -> ToolkitVersion:
    v = db.get(ToolkitVersion, version_id)
    if v is None:
        raise HTTPException(404, "Version not found")
    return v


@router.patch("/versions/{version_id}", response_model=VersionOut)
def update_version(version_id: uuid.UUID, body: VersionUpdate, db: Session = Depends(get_db), _: User = Depends(require_admin)):
    v = _get_version(db, version_id)
    if body.version_label is not None:
        v.version_label = body.version_label.strip() or v.version_label
    if body.clear_valid_until:
        v.valid_until = None
    elif body.valid_until is not None:
        v.valid_until = body.valid_until
    db.commit()
    return _version_out(v, _chunk_counts(db, [v.id]))


@router.post("/versions/{version_id}/reprocess", status_code=202)
def reprocess_version(version_id: uuid.UUID, db: Session = Depends(get_db), admin: User = Depends(require_admin)):
    v = _get_version(db, version_id)
    if v.status == VersionStatus.processing:
        raise HTTPException(409, "This version is already being processed")
    job = enqueue(db, JOB_TYPE, {"toolkit_version_id": str(v.id)}, created_by=admin.id)
    db.commit()
    return {"job_id": job.id}


@router.post("/versions/{version_id}/make-current", response_model=VersionOut)
def make_current(version_id: uuid.UUID, db: Session = Depends(get_db), _: User = Depends(require_admin)):
    """Roll back (or forward) to a specific ready version."""
    from datetime import datetime, timezone

    v = _get_version(db, version_id)
    if v.status != VersionStatus.ready:
        raise HTTPException(400, "Only a successfully processed version can be made current")
    now = datetime.now(timezone.utc)
    for other in db.scalars(select(ToolkitVersion).where(ToolkitVersion.toolkit_id == v.toolkit_id)):
        if other.id != v.id and other.is_current:
            other.is_current, other.archived_at = False, now
    v.is_current, v.archived_at = True, None
    db.commit()
    return _version_out(v, _chunk_counts(db, [v.id]))


@router.get("/versions/{version_id}/chunks", response_model=list[ChunkOut])
def version_chunks(version_id: uuid.UUID, db: Session = Depends(get_db), _: User = Depends(require_any)):
    _get_version(db, version_id)
    rows = db.execute(
        select(Chunk.id, Chunk.ordinal, Chunk.text, Chunk.location).where(Chunk.toolkit_version_id == version_id)
        .order_by(Chunk.ordinal)
    ).all()
    return [ChunkOut(id=r.id, ordinal=r.ordinal, text=r.text, location=r.location) for r in rows]


@router.get("/versions/{version_id}/slides", response_model=list[SlideOut])
def version_slides(version_id: uuid.UUID, db: Session = Depends(get_db), _: User = Depends(require_any)):
    _get_version(db, version_id)
    assets = db.scalars(select(SlideAsset).where(SlideAsset.toolkit_version_id == version_id).order_by(SlideAsset.slide_no))
    return [SlideOut(id=a.id, slide_no=a.slide_no, title=a.title, has_image=bool(a.image_path)) for a in assets]


@router.get("/slides/{asset_id}/image")
def slide_image(asset_id: uuid.UUID, db: Session = Depends(get_db), _: User = Depends(require_any)):
    a = db.get(SlideAsset, asset_id)
    if a is None or not a.image_path:
        raise HTTPException(404, "Image not available")
    return FileResponse(storage.path_for(a.image_path), media_type="image/png")


@router.get("/versions/{version_id}/download")
def download_version(version_id: uuid.UUID, db: Session = Depends(get_db), _: User = Depends(require_any)):
    v = _get_version(db, version_id)
    return FileResponse(storage.path_for(v.file_path), media_type=_MIME.get(v.mime), filename=v.filename)

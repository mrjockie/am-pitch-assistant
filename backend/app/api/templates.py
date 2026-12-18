import uuid

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.db import get_db
from app.models import DeckTemplate, User
from app.schemas import TemplateOut
from app.security import require_admin, require_any
from app.services import storage

router = APIRouter(prefix="/api/templates", tags=["templates"])


def inspect_layouts(data: bytes) -> list[dict]:
    """List slide layouts and their placeholders. The deck generator (Phase 3) maps content to layout names."""
    from app.services.pitch.render import open_template

    prs = open_template(data)
    layouts = []
    for i, layout in enumerate(prs.slide_layouts):
        layouts.append({
            "index": i,
            "name": layout.name,
            "placeholders": [
                {"idx": ph.placeholder_format.idx, "type": str(ph.placeholder_format.type).split(".")[-1].split(" ")[0],
                 "name": ph.name}
                for ph in layout.placeholders
            ],
        })
    return layouts


@router.get("", response_model=list[TemplateOut])
def list_templates(db: Session = Depends(get_db), _: User = Depends(require_any)):
    return db.scalars(select(DeckTemplate).order_by(DeckTemplate.created_at.desc())).all()


@router.post("", response_model=TemplateOut, status_code=201)
async def upload_template(
    file: UploadFile = File(...), name: str = Form(...), make_default: bool = Form(False),
    db: Session = Depends(get_db), admin: User = Depends(require_admin),
):
    fname = (file.filename or "").lower()
    if not (fname.endswith(".pptx") or fname.endswith(".potx")):
        raise HTTPException(400, "Upload a PowerPoint template (.pptx or .potx)")
    data = await file.read()
    try:
        layouts = inspect_layouts(data)
    except Exception:
        raise HTTPException(400, "This file could not be opened as a PowerPoint template")
    tid = uuid.uuid4()
    key = storage.put_bytes(f"templates/{tid}/{storage.safe_filename(file.filename or 'template.pptx')}", data)
    has_default = db.scalar(select(DeckTemplate.id).where(DeckTemplate.is_default.is_(True))) is not None
    t = DeckTemplate(id=tid, name=name.strip() or "Template", file_path=key, layouts=layouts,
                     is_default=make_default or not has_default, uploaded_by=admin.id)
    if t.is_default:
        db.execute(update(DeckTemplate).values(is_default=False))
    db.add(t)
    db.commit()
    return t


@router.post("/{template_id}/default", response_model=TemplateOut)
def set_default(template_id: uuid.UUID, db: Session = Depends(get_db), _: User = Depends(require_admin)):
    t = db.get(DeckTemplate, template_id)
    if t is None:
        raise HTTPException(404, "Template not found")
    db.execute(update(DeckTemplate).values(is_default=False))
    t.is_default = True
    db.commit()
    return t


@router.delete("/{template_id}", status_code=204)
def delete_template(template_id: uuid.UUID, db: Session = Depends(get_db), _: User = Depends(require_admin)):
    t = db.get(DeckTemplate, template_id)
    if t is None:
        raise HTTPException(404, "Template not found")
    if t.is_default:
        raise HTTPException(400, "Make another template the default before deleting this one")
    db.delete(t)
    db.commit()


@router.get("/{template_id}/download")
def download_template(template_id: uuid.UUID, db: Session = Depends(get_db), _: User = Depends(require_any)):
    t = db.get(DeckTemplate, template_id)
    if t is None:
        raise HTTPException(404, "Template not found")
    return FileResponse(storage.path_for(t.file_path), filename=f"{t.name}.pptx")

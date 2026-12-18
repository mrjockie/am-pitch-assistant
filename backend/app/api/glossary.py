import csv
import io
import uuid

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from fastapi.responses import StreamingResponse
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db import get_db
from app.models import GlossaryTerm, User
from app.schemas import GlossaryIn, GlossaryOut
from app.security import require_admin, require_any

router = APIRouter(prefix="/api/glossary", tags=["glossary"])

CSV_HEADER = ["term_en", "term_id", "keep_as_is", "notes"]


def _find(db: Session, term_en: str) -> GlossaryTerm | None:
    return db.scalar(select(GlossaryTerm).where(func.lower(GlossaryTerm.term_en) == term_en.strip().lower()))


@router.get("", response_model=list[GlossaryOut])
def list_terms(db: Session = Depends(get_db), _: User = Depends(require_any)):
    return db.scalars(select(GlossaryTerm).order_by(func.lower(GlossaryTerm.term_en))).all()


@router.post("", response_model=GlossaryOut, status_code=201)
def create_term(body: GlossaryIn, db: Session = Depends(get_db), _: User = Depends(require_admin)):
    if _find(db, body.term_en):
        raise HTTPException(409, "This term already exists")
    if not body.keep_as_is and not body.term_id.strip():
        raise HTTPException(400, "Give the Bahasa Indonesia term, or tick 'keep as-is'")
    t = GlossaryTerm(term_en=body.term_en.strip(), term_id=body.term_id.strip() or body.term_en.strip(),
                     keep_as_is=body.keep_as_is, notes=body.notes)
    db.add(t)
    db.commit()
    return t


@router.put("/{term_uuid}", response_model=GlossaryOut)
def update_term(term_uuid: uuid.UUID, body: GlossaryIn, db: Session = Depends(get_db), _: User = Depends(require_admin)):
    t = db.get(GlossaryTerm, term_uuid)
    if t is None:
        raise HTTPException(404, "Term not found")
    other = _find(db, body.term_en)
    if other and other.id != t.id:
        raise HTTPException(409, "Another entry already uses this English term")
    t.term_en = body.term_en.strip()
    t.term_id = body.term_id.strip() or t.term_en
    t.keep_as_is = body.keep_as_is
    t.notes = body.notes
    db.commit()
    return t


@router.delete("/{term_uuid}", status_code=204)
def delete_term(term_uuid: uuid.UUID, db: Session = Depends(get_db), _: User = Depends(require_admin)):
    t = db.get(GlossaryTerm, term_uuid)
    if t is None:
        raise HTTPException(404, "Term not found")
    db.delete(t)
    db.commit()


@router.post("/import")
async def import_csv(file: UploadFile = File(...), db: Session = Depends(get_db), _: User = Depends(require_admin)):
    """CSV columns: term_en, term_id, keep_as_is (yes/no), notes. Existing terms are updated."""
    text = (await file.read()).decode("utf-8-sig")
    reader = csv.DictReader(io.StringIO(text))
    if not reader.fieldnames or "term_en" not in reader.fieldnames:
        raise HTTPException(400, f"CSV needs a header row with: {', '.join(CSV_HEADER)}")
    created = updated = 0
    for row in reader:
        en = (row.get("term_en") or "").strip()
        if not en:
            continue
        keep = (row.get("keep_as_is") or "").strip().lower() in {"1", "yes", "y", "true", "ya"}
        term_id = (row.get("term_id") or "").strip() or en
        t = _find(db, en)
        if t:
            t.term_id, t.keep_as_is, t.notes = term_id, keep, row.get("notes") or t.notes
            updated += 1
        else:
            db.add(GlossaryTerm(term_en=en, term_id=term_id, keep_as_is=keep, notes=row.get("notes") or None))
            created += 1
        db.flush()
    db.commit()
    return {"created": created, "updated": updated}


@router.get("/export")
def export_csv(db: Session = Depends(get_db), _: User = Depends(require_any)):
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(CSV_HEADER)
    for t in db.scalars(select(GlossaryTerm).order_by(func.lower(GlossaryTerm.term_en))):
        w.writerow([t.term_en, t.term_id, "yes" if t.keep_as_is else "no", t.notes or ""])
    return StreamingResponse(iter([buf.getvalue()]), media_type="text/csv",
                             headers={"Content-Disposition": "attachment; filename=glossary.csv"})

"""Pitch drafts (Phase 3): generate, review, edit, regenerate parts, switch language, download files."""
import copy
import uuid
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.projects import _load
from app.db import get_db
from app.models import DeckTemplate, PitchDraft, PitchProject, ProjectStatus, SlideAsset, User
from app.schemas import DraftDetail, DraftGenerateIn, DraftSummary, JobOut, RegenerateIn, SlideEditIn, TranslateIn
from app.security import require_any
from app.services import storage
from app.services.pitch import generate as gen
from app.services.pitch.render import render_docx, render_pdf, render_pptx, safe_name
from app.worker.queue import enqueue
from app.services.usage import track, track_now

router = APIRouter(prefix="/api/projects/{project_id}/drafts", tags=["pitch"])

MIME = {
    "pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "pdf": "application/pdf",
}


def _draft(db: Session, project: PitchProject, draft_id: uuid.UUID) -> PitchDraft:
    d = db.get(PitchDraft, draft_id)
    if d is None or d.project_id != project.id:
        raise HTTPException(404, "Draft not found")
    return d


def _require_ready(project: PitchProject) -> None:
    if project.status != ProjectStatus.confirmed.value:
        raise HTTPException(409, "Confirm the problems and solutions first (the project is not confirmed)")


JOB_EVENTS = {gen.GENERATE_JOB: "pitch_generated", gen.REGEN_SLIDE_JOB: "slide_regenerated",
              gen.REGEN_SCRIPT_JOB: "script_regenerated", gen.TRANSLATE_JOB: "pitch_translated"}


def _job(db: Session, project: PitchProject, user: User, job_type: str, payload: dict) -> JobOut:
    job = enqueue(db, job_type, {"project_id": str(project.id), "user_id": str(user.id), **payload},
                  created_by=user.id, project_id=project.id)
    track(db, user.id, JOB_EVENTS[job_type], project.id)
    db.commit()
    return JobOut.model_validate(job)


def _detail(db: Session, project: PitchProject, d: PitchDraft) -> DraftDetail:
    latest = gen.current_draft(db, project.id)
    tmpl = db.get(DeckTemplate, d.template_id) if d.template_id else None
    src = {f"S{s.ordinal}": {"url": s.url, "title": s.title, "publisher": s.publisher, "retrieved_at": s.retrieved_at.isoformat()}
           for s in project.sources}
    relevant = [p for p in project.problems if p.decision == "relevant"]
    return DraftDetail.model_validate(d).model_copy(update={
        "warning_count": len(d.warnings or []),
        "sources": src,
        "problems": [{"qid": f"Q{i}", "statement": p.statement} for i, p in enumerate(relevant, start=1)],
        "outdated": d.based_on_confirmed_at != project.confirmed_at,
        "template_name": tmpl.name if tmpl else None,
        "is_current": latest is not None and latest.id == d.id,
    })


@router.get("", response_model=list[DraftSummary])
def list_drafts(project_id: uuid.UUID, db: Session = Depends(get_db), user: User = Depends(require_any)):
    _load(db, project_id, user)
    rows = db.scalars(select(PitchDraft).where(PitchDraft.project_id == project_id).order_by(PitchDraft.version_no.desc()))
    return [DraftSummary.model_validate(d).model_copy(update={"warning_count": len(d.warnings or [])}) for d in rows]


@router.post("", response_model=JobOut, status_code=202)
def generate(project_id: uuid.UUID, body: DraftGenerateIn, db: Session = Depends(get_db), user: User = Depends(require_any)):
    project = _load(db, project_id, user, write=True)
    _require_ready(project)
    return _job(db, project, user, gen.GENERATE_JOB, {"language": body.language or project.output_language})


@router.get("/current", response_model=DraftDetail)
def current(project_id: uuid.UUID, db: Session = Depends(get_db), user: User = Depends(require_any)):
    project = _load(db, project_id, user)
    d = gen.current_draft(db, project.id)
    if d is None:
        raise HTTPException(404, "No pitch has been generated yet")
    return _detail(db, project, d)


@router.get("/{draft_id}", response_model=DraftDetail)
def get_draft(project_id: uuid.UUID, draft_id: uuid.UUID, db: Session = Depends(get_db), user: User = Depends(require_any)):
    project = _load(db, project_id, user)
    return _detail(db, project, _draft(db, project, draft_id))


@router.patch("/{draft_id}/slides/{index}", response_model=DraftDetail)
def edit_slide(project_id: uuid.UUID, draft_id: uuid.UUID, index: int, body: SlideEditIn,
               db: Session = Depends(get_db), user: User = Depends(require_any)):
    project = _load(db, project_id, user, write=True)
    _require_ready(project)
    d = _draft(db, project, draft_id)
    try:
        new = gen.edit_slide(db, d, index, body.model_dump(exclude_unset=True), user.id)
    except gen.PitchError as e:
        raise HTTPException(409, str(e))
    track_now(db, user.id, "slide_edited", project.id)
    return _detail(db, project, new)


@router.post("/{draft_id}/slides/{index}/regenerate", response_model=JobOut, status_code=202)
def regenerate_slide(project_id: uuid.UUID, draft_id: uuid.UUID, index: int, body: RegenerateIn,
                     db: Session = Depends(get_db), user: User = Depends(require_any)):
    project = _load(db, project_id, user, write=True)
    _require_ready(project)
    d = _draft(db, project, draft_id)
    if not 0 <= index < len(gen.main_slides(d.slides)):
        raise HTTPException(422, "Only main slides can be regenerated")
    return _job(db, project, user, gen.REGEN_SLIDE_JOB, {"draft_id": str(d.id), "index": index, "instruction": body.instruction})


@router.post("/{draft_id}/script/{part}/regenerate", response_model=JobOut, status_code=202)
def regenerate_script(project_id: uuid.UUID, draft_id: uuid.UUID, part: str, body: RegenerateIn,
                      db: Session = Depends(get_db), user: User = Depends(require_any)):
    project = _load(db, project_id, user, write=True)
    _require_ready(project)
    if part not in gen.SCRIPT_PARTS:
        raise HTTPException(422, f"Part must be one of: {', '.join(gen.SCRIPT_PARTS)}")
    d = _draft(db, project, draft_id)
    return _job(db, project, user, gen.REGEN_SCRIPT_JOB, {"draft_id": str(d.id), "part": part, "instruction": body.instruction})


@router.post("/{draft_id}/translate", response_model=JobOut, status_code=202)
def translate(project_id: uuid.UUID, draft_id: uuid.UUID, body: TranslateIn, db: Session = Depends(get_db),
              user: User = Depends(require_any)):
    project = _load(db, project_id, user, write=True)
    _require_ready(project)
    d = _draft(db, project, draft_id)
    if d.language == body.language:
        raise HTTPException(409, "The draft is already in this language")
    return _job(db, project, user, gen.TRANSLATE_JOB, {"draft_id": str(d.id), "language": body.language})


@router.post("/{draft_id}/restore", response_model=DraftDetail)
def restore(project_id: uuid.UUID, draft_id: uuid.UUID, db: Session = Depends(get_db), user: User = Depends(require_any)):
    project = _load(db, project_id, user, write=True)
    d = _draft(db, project, draft_id)
    new = PitchDraft(project_id=project.id, version_no=gen._next_version(db, project.id), language=d.language,
                     reason=f"Restored version {d.version_no}", solution=copy.deepcopy(d.solution),
                     slides=copy.deepcopy(d.slides), script=copy.deepcopy(d.script), passages=copy.deepcopy(d.passages),
                     warnings=list(d.warnings or []), template_id=d.template_id,
                     based_on_confirmed_at=d.based_on_confirmed_at, created_by=user.id,
                     prompt_versions=copy.deepcopy(d.prompt_versions))
    db.add(new)
    db.commit()
    return _detail(db, project, new)


@router.get("/{draft_id}/download/{fmt}")
def download(project_id: uuid.UUID, draft_id: uuid.UUID, fmt: str, db: Session = Depends(get_db),
             user: User = Depends(require_any)):
    project = _load(db, project_id, user)
    d = _draft(db, project, draft_id)
    if fmt not in MIME:
        raise HTTPException(404, "Format must be pptx, docx or pdf")
    track_now(db, user.id, "pitch_downloaded", project.id, format=fmt, language=d.language)
    data = {"language": d.language, "solution": d.solution, "slides": d.slides, "script": d.script}
    if fmt == "pptx":
        tmpl = db.get(DeckTemplate, d.template_id) if d.template_id else None
        template = storage.read_bytes(tmpl.file_path) if tmpl else None
        images = {}
        for s in d.slides:
            aid = s.get("image_asset_id")
            if aid:
                asset = db.get(SlideAsset, uuid.UUID(aid))
                if asset is not None and asset.image_path:
                    try:
                        images[aid] = storage.read_bytes(asset.image_path)
                    except OSError:
                        pass
        content = render_pptx(data, project.client_name, template, images)
    else:
        refs = sorted({f"[{pid}] {p['label']}" for pid, p in (d.passages or {}).items()
                       if any(pid in (s.get("passage_ids") or []) for s in d.slides)}, key=lambda x: int(x[2:x.index("]")]))
        meta = {"client_name": project.client_name, "persona": project.persona, "pitch_length": project.pitch_length,
                "version_no": d.version_no, "references": refs}
        content = render_docx(data, meta) if fmt == "docx" else render_pdf(data, meta)
    kind = "deck" if fmt == "pptx" else "script"
    filename = f"{safe_name(project.client_name)}_{kind}_v{d.version_no}_{d.language}.{fmt}"
    return Response(content, media_type=MIME[fmt],
                    headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(filename)}"})

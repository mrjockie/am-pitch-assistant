"""Pitch projects: create, research, review problems and mappings, confirm (Phase 2)."""
import uuid

from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.db import get_db
from app.models import (
    Job,
    PitchProject,
    ProblemStatement,
    ProjectSnapshot,
    ProjectStatus as S,
    Role,
    SolutionMapping,
    User,
)
from app.schemas import (
    JobOut,
    MappingCreate,
    MappingOut,
    MappingUpdate,
    ProblemCreate,
    ProblemOut,
    ProblemUpdate,
    ProjectCreate,
    ProjectDetail,
    ProjectOut,
    ProjectUpdate,
    ReorderIn,
    SnapshotOut,
)
from app.security import require_any
from app.services.projects import workflow as wf
from app.services.projects.mapping import manual_mapping
from app.services.projects.research import MAP_JOB, RESEARCH_JOB
from app.services.projects.snapshots import restore_snapshot, take_snapshot
from app.services.usage import track
from app.worker.queue import enqueue

router = APIRouter(prefix="/api/projects", tags=["projects"])

PITCH_LENGTHS = {15, 30, 45}


# ------------------------------------------------------------------ helpers
def _conflict(e: Exception) -> HTTPException:
    return HTTPException(409, str(e))


def _load(db: Session, project_id: uuid.UUID, user: User, write: bool = False) -> PitchProject:
    """AMs see only their own projects; managers and admins can read all. Only the owner (or an admin) writes."""
    project = db.get(PitchProject, project_id, options=[
        selectinload(PitchProject.problems).selectinload(ProblemStatement.mappings),
        selectinload(PitchProject.sources),
    ])
    if project is None:
        raise HTTPException(404, "Project not found")
    is_owner = project.owner_id == user.id
    if not is_owner and user.role == Role.am:
        raise HTTPException(404, "Project not found")
    if write and not (is_owner or user.role == Role.admin):
        raise HTTPException(403, "Only the project owner can change this project")
    return project


def _problem(project: PitchProject, problem_id: uuid.UUID) -> ProblemStatement:
    p = next((p for p in project.problems if p.id == problem_id), None)
    if p is None:
        raise HTTPException(404, "Problem statement not found")
    return p


def _latest_job(db: Session, project_id: uuid.UUID) -> Job | None:
    return db.scalar(select(Job).where(Job.project_id == project_id).order_by(Job.created_at.desc()).limit(1))


def _detail(db: Session, project: PitchProject, user: User) -> ProjectDetail:
    db.refresh(project)
    owner = db.get(User, project.owner_id)
    job = _latest_job(db, project.id)
    can_edit = (project.owner_id == user.id or user.role == Role.admin)
    out = ProjectDetail.model_validate(project, from_attributes=True).model_copy(update={
        "owner_name": owner.name if owner else None,
        "problem_count": len(project.problems),
        "blockers": wf.confirmation_blockers(project) if project.status == S.awaiting_confirmation.value else [],
        "job": JobOut.model_validate(job) if job else None,
        "can_edit": can_edit,
    })
    return out


def _start_research(db: Session, project: PitchProject, user: User) -> Job:
    try:
        wf.transition(project, S.researching)
    except wf.WorkflowError as e:
        raise _conflict(e)
    project.research_error = None
    track(db, user.id, "research_started", project.id)
    return enqueue(db, RESEARCH_JOB, {"project_id": str(project.id), "user_id": str(user.id)},
                   created_by=user.id, project_id=project.id)


def _enqueue_mapping(db: Session, project: PitchProject, problems: list[ProblemStatement], user: User) -> Job:
    for p in problems:
        p.mapping_status = "mapping"
    return enqueue(db, MAP_JOB, {"project_id": str(project.id), "user_id": str(user.id),
                                 "problem_ids": [str(p.id) for p in problems]},
                   created_by=user.id, project_id=project.id)


# ------------------------------------------------------------------ projects
@router.get("", response_model=list[ProjectOut])
def list_projects(mine: bool = False, db: Session = Depends(get_db), user: User = Depends(require_any)):
    q = select(PitchProject, User.name, func.count(ProblemStatement.id)).join(User, User.id == PitchProject.owner_id) \
        .outerjoin(ProblemStatement, ProblemStatement.project_id == PitchProject.id) \
        .group_by(PitchProject.id, User.name).order_by(PitchProject.updated_at.desc())
    if user.role == Role.am or mine:
        q = q.where(PitchProject.owner_id == user.id)
    out = []
    for project, owner_name, n in db.execute(q):
        out.append(ProjectOut.model_validate(project).model_copy(update={"owner_name": owner_name, "problem_count": n}))
    return out


@router.post("", response_model=ProjectDetail, status_code=201)
def create_project(body: ProjectCreate, db: Session = Depends(get_db), user: User = Depends(require_any)):
    if body.pitch_length not in PITCH_LENGTHS:
        raise HTTPException(422, "Pitch length must be 15, 30 or 45 minutes")
    project = PitchProject(
        owner_id=user.id, client_name=body.client_name.strip(), client_name_norm=wf.normalize_client_name(body.client_name),
        industry=(body.industry or "").strip() or None, persona=(body.persona or "").strip() or None,
        meeting_notes=(body.meeting_notes or "").strip() or None, meeting_date=body.meeting_date,
        output_language=body.output_language, pitch_length=body.pitch_length, status=S.draft.value,
    )
    db.add(project)
    db.flush()
    track(db, user.id, "project_created", project.id)
    for i, text in enumerate(t.strip() for t in body.known_problems if t and t.strip()):
        db.add(ProblemStatement(project_id=project.id, statement=text[:2000], category="client_specific",
                                confidence="high", origin="am", decision="relevant", rank=i,
                                evidence="Provided by the Account Manager"))
    if body.start_research:
        db.flush()
        db.refresh(project)
        _start_research(db, project, user)
    db.commit()
    return _detail(db, project, user)


@router.get("/{project_id}", response_model=ProjectDetail)
def get_project(project_id: uuid.UUID, db: Session = Depends(get_db), user: User = Depends(require_any)):
    return _detail(db, _load(db, project_id, user), user)


@router.patch("/{project_id}", response_model=ProjectDetail)
def update_project(project_id: uuid.UUID, body: ProjectUpdate, db: Session = Depends(get_db),
                   user: User = Depends(require_any)):
    project = _load(db, project_id, user, write=True)
    if project.status == S.researching.value:
        raise HTTPException(409, "Wait until research has finished")
    data = body.model_dump(exclude_unset=True)
    if "pitch_length" in data and data["pitch_length"] not in PITCH_LENGTHS:
        raise HTTPException(422, "Pitch length must be 15, 30 or 45 minutes")
    for k, v in data.items():
        if isinstance(v, str):
            v = v.strip() or None
        if k == "client_name":
            if not v:
                raise HTTPException(422, "Client name is required")
            project.client_name_norm = wf.normalize_client_name(v)
        setattr(project, k, v)
    db.commit()
    return _detail(db, project, user)


@router.delete("/{project_id}", status_code=204)
def delete_project(project_id: uuid.UUID, db: Session = Depends(get_db), user: User = Depends(require_any)):
    project = _load(db, project_id, user, write=True)
    if project.status == S.researching.value:
        raise HTTPException(409, "Wait until research has finished")
    db.delete(project)
    db.commit()
    return Response(status_code=204)


@router.post("/{project_id}/research", response_model=ProjectDetail, status_code=202)
def start_research(project_id: uuid.UUID, db: Session = Depends(get_db), user: User = Depends(require_any)):
    """Start research, or re-run it. A re-run keeps AM-written and already-decided problems."""
    project = _load(db, project_id, user, write=True)
    _start_research(db, project, user)
    db.commit()
    return _detail(db, project, user)


@router.post("/{project_id}/confirm", response_model=ProjectDetail)
def confirm_project(project_id: uuid.UUID, db: Session = Depends(get_db), user: User = Depends(require_any)):
    project = _load(db, project_id, user, write=True)
    try:
        wf.confirm(db, project, user.id)
    except wf.WorkflowError as e:
        raise _conflict(e)
    take_snapshot(db, project, "Confirmed by AM", user.id)
    track(db, user.id, "project_confirmed", project.id)
    db.commit()
    return _detail(db, project, user)


@router.post("/{project_id}/reopen", response_model=ProjectDetail)
def reopen_project(project_id: uuid.UUID, db: Session = Depends(get_db), user: User = Depends(require_any)):
    project = _load(db, project_id, user, write=True)
    try:
        wf.reopen(project)
    except wf.WorkflowError as e:
        raise _conflict(e)
    db.commit()
    return _detail(db, project, user)


# ------------------------------------------------------------------ problems
@router.post("/{project_id}/problems", response_model=ProblemOut, status_code=201)
def add_problem(project_id: uuid.UUID, body: ProblemCreate, db: Session = Depends(get_db),
                user: User = Depends(require_any)):
    """'New' problem written by the AM. It is marked relevant and mapped to products in the background."""
    project = _load(db, project_id, user, write=True)
    try:
        wf.require_editable(project)
    except wf.WorkflowError as e:
        raise _conflict(e)
    p = ProblemStatement(project_id=project.id, statement=body.statement.strip(),
                         evidence=(body.evidence or "").strip() or "Provided by the Account Manager",
                         category="client_specific", confidence="high", origin="am", decision="relevant",
                         rank=max((x.rank for x in project.problems), default=-1) + 1)
    db.add(p)
    db.flush()
    _enqueue_mapping(db, project, [p], user)
    db.commit()
    db.refresh(p)
    return p


@router.patch("/{project_id}/problems/{problem_id}", response_model=ProblemOut)
def update_problem(project_id: uuid.UUID, problem_id: uuid.UUID, body: ProblemUpdate, db: Session = Depends(get_db),
                   user: User = Depends(require_any)):
    project = _load(db, project_id, user, write=True)
    p = _problem(project, problem_id)
    try:
        wf.require_editable(project)
        data = body.model_dump(exclude_unset=True)
        if data.get("statement") and data["statement"].strip() != p.statement:
            if p.original_statement is None:
                p.original_statement = p.statement
            p.statement = data["statement"].strip()
        if "decision" in data:
            wf.apply_decision(p, data["decision"], data.get("served_by"), data.get("competitor_name"), data.get("reason"))
        elif "reason" in data:
            p.decision_reason = (data["reason"] or "").strip() or None
    except wf.WorkflowError as e:
        raise _conflict(e)
    db.commit()
    db.refresh(p)
    return p


@router.delete("/{project_id}/problems/{problem_id}", status_code=204)
def delete_problem(project_id: uuid.UUID, problem_id: uuid.UUID, db: Session = Depends(get_db),
                   user: User = Depends(require_any)):
    """Only problems the AM wrote can be deleted. AI problems are marked 'Not relevant' instead, so the
    feedback can improve later research."""
    project = _load(db, project_id, user, write=True)
    p = _problem(project, problem_id)
    try:
        wf.require_editable(project)
    except wf.WorkflowError as e:
        raise _conflict(e)
    if p.origin != "am":
        raise HTTPException(409, "Mark AI-suggested problems as 'Not relevant' instead of deleting them")
    db.delete(p)
    db.flush()
    wf.renumber([x for x in project.problems if x.id != p.id])
    db.commit()
    return Response(status_code=204)


@router.post("/{project_id}/problems/reorder", response_model=list[ProblemOut])
def reorder_problems(project_id: uuid.UUID, body: ReorderIn, db: Session = Depends(get_db),
                     user: User = Depends(require_any)):
    project = _load(db, project_id, user, write=True)
    try:
        wf.require_editable(project)
    except wf.WorkflowError as e:
        raise _conflict(e)
    by_id = {p.id: p for p in project.problems}
    if set(body.order) != set(by_id):
        raise HTTPException(422, "The order must list every problem of the project exactly once")
    wf.renumber([by_id[i] for i in body.order])
    db.commit()
    return sorted(by_id.values(), key=lambda p: p.rank)


@router.post("/{project_id}/problems/{problem_id}/remap", response_model=JobOut, status_code=202)
def remap_problem(project_id: uuid.UUID, problem_id: uuid.UUID, db: Session = Depends(get_db),
                  user: User = Depends(require_any)):
    """Find products again (e.g. after the AM edited the wording). Products added by hand are kept."""
    project = _load(db, project_id, user, write=True)
    p = _problem(project, problem_id)
    try:
        wf.require_editable(project)
    except wf.WorkflowError as e:
        raise _conflict(e)
    if p.mapping_status == "mapping":
        raise HTTPException(409, "Mapping is already running for this problem")
    job = _enqueue_mapping(db, project, [p], user)
    db.commit()
    return job


# ------------------------------------------------------------------ mappings
@router.post("/{project_id}/problems/{problem_id}/mappings", response_model=MappingOut, status_code=201)
def add_mapping(project_id: uuid.UUID, problem_id: uuid.UUID, body: MappingCreate, db: Session = Depends(get_db),
                user: User = Depends(require_any)):
    project = _load(db, project_id, user, write=True)
    p = _problem(project, problem_id)
    try:
        wf.require_editable(project)
        mp = manual_mapping(db, project, p, body.toolkit_id, body.rationale)
    except wf.WorkflowError as e:
        raise _conflict(e)
    except LookupError as e:
        raise HTTPException(422, str(e))
    db.commit()
    db.refresh(mp)
    return mp


def _mapping(db: Session, project: PitchProject, mapping_id: uuid.UUID) -> SolutionMapping:
    mp = db.get(SolutionMapping, mapping_id)
    if mp is None or mp.problem_id not in {p.id for p in project.problems}:
        raise HTTPException(404, "Mapping not found")
    return mp


@router.patch("/{project_id}/mappings/{mapping_id}", response_model=MappingOut)
def update_mapping(project_id: uuid.UUID, mapping_id: uuid.UUID, body: MappingUpdate, db: Session = Depends(get_db),
                   user: User = Depends(require_any)):
    project = _load(db, project_id, user, write=True)
    try:
        wf.require_editable(project)
    except wf.WorkflowError as e:
        raise _conflict(e)
    mp = _mapping(db, project, mapping_id)
    data = body.model_dump(exclude_unset=True)
    if "selected" in data and data["selected"] is not None:
        mp.selected = data["selected"]
    if "rationale" in data:
        mp.rationale = (data["rationale"] or "").strip() or None
    db.commit()
    db.refresh(mp)
    return mp


@router.delete("/{project_id}/mappings/{mapping_id}", status_code=204)
def delete_mapping(project_id: uuid.UUID, mapping_id: uuid.UUID, db: Session = Depends(get_db),
                   user: User = Depends(require_any)):
    project = _load(db, project_id, user, write=True)
    try:
        wf.require_editable(project)
    except wf.WorkflowError as e:
        raise _conflict(e)
    mp = _mapping(db, project, mapping_id)
    db.delete(mp)
    db.commit()
    return Response(status_code=204)


# ------------------------------------------------------------------ history
@router.get("/{project_id}/snapshots", response_model=list[SnapshotOut])
def list_snapshots(project_id: uuid.UUID, db: Session = Depends(get_db), user: User = Depends(require_any)):
    _load(db, project_id, user)
    return list(db.scalars(select(ProjectSnapshot).where(ProjectSnapshot.project_id == project_id)
                           .order_by(ProjectSnapshot.version_no.desc())))


@router.post("/{project_id}/snapshots/{snapshot_id}/restore", response_model=ProjectDetail)
def restore(project_id: uuid.UUID, snapshot_id: uuid.UUID, db: Session = Depends(get_db),
            user: User = Depends(require_any)):
    project = _load(db, project_id, user, write=True)
    snap = db.get(ProjectSnapshot, snapshot_id)
    if snap is None or snap.project_id != project.id:
        raise HTTPException(404, "Version not found")
    try:
        take_snapshot(db, project, f"Before restoring version {snap.version_no}", user.id)
        restore_snapshot(db, project, snap)
    except wf.WorkflowError as e:
        raise _conflict(e)
    take_snapshot(db, project, f"Restored version {snap.version_no}", user.id)
    db.commit()
    return _detail(db, project, user)

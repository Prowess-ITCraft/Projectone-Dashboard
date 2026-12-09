import uuid

from fastapi import APIRouter, Response

from app.api.deps import CurrentUser, SessionDep
from app.models import Project, User
from app.schemas.common import AssignmentOut, ReassignIn, SetEngineersIn
from app.services import assignments
from app.services.access import ACTIVE, relation, sees_all_projects, standing, visible_project, visible_project_ids

router = APIRouter(tags=["projects"])


def _out(rows: list[assignments.Assigned]) -> list[AssignmentOut]:
    return [AssignmentOut.model_validate(r, from_attributes=True) for r in rows]


async def _for_reader(session: SessionDep, user: User, rows: list[assignments.Assigned]) -> list[AssignmentOut]:
    """What a reader gets: everything for an Admin and for an engineer active on the project (assigned now, project in
    progress); for an engineer who may only view it (past), the names without the email addresses."""
    out = _out(rows)
    if await sees_all_projects(session, user) or not out:
        return out
    active = (await standing(session, user)).active
    projects = {p.id: p for p in [await session.get_one(Project, pid) for pid in {a.project_id for a in out}]}
    return [
        a if relation(projects[a.project_id], active) == ACTIVE else a.model_copy(update={"email": None}) for a in out
    ]


@router.get("/assignments", response_model=list[AssignmentOut])
async def list_assignments(user: CurrentUser, session: SessionDep) -> list[AssignmentOut]:
    """Active assignments of the projects the user may see: every one for an Admin; for an engineer, those of the
    projects they are or were on (email addresses only where they are active)."""
    rows = await assignments.active_for_projects(session, await visible_project_ids(session, user))
    return await _for_reader(session, user, rows)


@router.get("/projects/{project_id}/assignments", response_model=list[AssignmentOut])
async def project_assignments(project_id: uuid.UUID, user: CurrentUser, session: SessionDep) -> list[AssignmentOut]:
    project = await visible_project(session, user, project_id)
    return await _for_reader(session, user, await assignments.active_for_projects(session, {project.id}))


@router.put("/projects/{project_id}/assignments", response_model=list[AssignmentOut])
async def set_project_engineers(
    project_id: uuid.UUID, body: SetEngineersIn, user: CurrentUser, session: SessionDep
) -> list[AssignmentOut]:
    project = await visible_project(session, user, project_id)
    await assignments.set_engineers(session, user, project, body.engineer_ids)
    return _out(await assignments.active_for_projects(session, {project.id}))


@router.delete("/projects/{project_id}/assignments/{engineer_id}", status_code=204)
async def remove_project_engineer(
    project_id: uuid.UUID, engineer_id: uuid.UUID, user: CurrentUser, session: SessionDep
) -> Response:
    project = await visible_project(session, user, project_id)
    await assignments.remove_engineer(session, user, project, engineer_id)
    return Response(status_code=204)


@router.post("/projects/{project_id}/reassign", response_model=list[AssignmentOut])
async def reassign_project(
    project_id: uuid.UUID, body: ReassignIn, user: CurrentUser, session: SessionDep
) -> list[AssignmentOut]:
    """Hands the project over: the first engineer keeps view-only access, the second continues the work."""
    project = await visible_project(session, user, project_id)
    await assignments.reassign(session, user, project, body.from_id, body.to_id)
    return _out(await assignments.active_for_projects(session, {project.id}))

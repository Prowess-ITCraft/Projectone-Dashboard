"""A project's customer lookup sheet. Every route first finds the project among those the user may see (404 for a
never-assigned engineer; an engineer who was ever on it reads it, whatever its status). Uploading needs
`manage_lookup`."""

import uuid

from fastapi import APIRouter

from app.api.deps import CurrentUser, SessionDep
from app.schemas.common import CurrentLookupOut, LookupIn, LookupOut, LookupTableOut
from app.services import lookups
from app.services.access import visible_project

router = APIRouter(prefix="/projects/{project_id}/lookups/domain", tags=["lookups"])


@router.post("/preview", response_model=LookupTableOut)
async def preview(project_id: uuid.UUID, body: LookupIn, user: CurrentUser, session: SessionDep) -> LookupTableOut:
    """Reads the file and returns the table, counts and warnings. Saves nothing."""
    await visible_project(session, user, project_id)
    return await lookups.preview(session, user, body.name, body.content)


@router.post("", status_code=201, response_model=LookupOut)
async def save(project_id: uuid.UUID, body: LookupIn, user: CurrentUser, session: SessionDep) -> LookupOut:
    project = await visible_project(session, user, project_id)
    return await lookups.save(session, user, project, body.name, body.content)


@router.get("", response_model=CurrentLookupOut)
async def current(project_id: uuid.UUID, user: CurrentUser, session: SessionDep) -> CurrentLookupOut:
    project = await visible_project(session, user, project_id)
    return CurrentLookupOut(lookup=await lookups.current(session, user, project))

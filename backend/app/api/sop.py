"""SOP step sets, read only for now. Every route needs `manage_sop`, which only an Admin has; the service checks it."""

import uuid

from fastapi import APIRouter

from app.api.deps import CurrentUser, SessionDep
from app.schemas.sop import SopSetOut, SopStepOut, SopVersionOut
from app.services import sop

router = APIRouter(prefix="/sop-sets", tags=["sop"])


@router.get("", response_model=list[SopSetOut])
async def list_sets(user: CurrentUser, session: SessionDep) -> list[SopSetOut]:
    return [SopSetOut.model_validate(s, from_attributes=True) for s in await sop.list_sets(session, user)]


@router.get("/{set_id}/versions", response_model=list[SopVersionOut])
async def list_versions(set_id: uuid.UUID, user: CurrentUser, session: SessionDep) -> list[SopVersionOut]:
    rows = await sop.list_versions(session, user, set_id)
    return [SopVersionOut.model_validate(v, from_attributes=True) for v in rows]


@router.get("/{set_id}/versions/{version_id}/steps", response_model=list[SopStepOut])
async def list_steps(
    set_id: uuid.UUID, version_id: uuid.UUID, user: CurrentUser, session: SessionDep
) -> list[SopStepOut]:
    rows = await sop.list_steps(session, user, set_id, version_id)
    return [SopStepOut.model_validate(s, from_attributes=True) for s in rows]

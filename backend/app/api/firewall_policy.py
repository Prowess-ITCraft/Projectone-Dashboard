"""A project's firewall policy sheet, beside its domain lookup (`api/lookups.py`) and with the same access: every route
first finds the project among those the user may see (404 for a never-assigned engineer; an engineer who was ever on it
reads it, whatever its status). Uploading needs `manage_lookup`."""

import uuid

from fastapi import APIRouter

from app.api.deps import CurrentUser, SessionDep
from app.schemas.common import CurrentFirewallPolicyOut, FirewallPolicyOut, FirewallPolicyTableOut, LookupIn
from app.services import firewall_policy
from app.services.access import visible_project

router = APIRouter(prefix="/projects/{project_id}/lookups/firewall_policy", tags=["lookups"])


@router.post("/preview", response_model=FirewallPolicyTableOut)
async def preview(
    project_id: uuid.UUID, body: LookupIn, user: CurrentUser, session: SessionDep
) -> FirewallPolicyTableOut:
    """Reads the file and returns the views, counts and warnings. Saves nothing."""
    await visible_project(session, user, project_id)
    return await firewall_policy.preview(session, user, body.name, body.content)


@router.post("", status_code=201, response_model=FirewallPolicyOut)
async def save(project_id: uuid.UUID, body: LookupIn, user: CurrentUser, session: SessionDep) -> FirewallPolicyOut:
    project = await visible_project(session, user, project_id)
    return await firewall_policy.save(session, user, project, body.name, body.content)


@router.get("", response_model=CurrentFirewallPolicyOut)
async def current(project_id: uuid.UUID, user: CurrentUser, session: SessionDep) -> CurrentFirewallPolicyOut:
    project = await visible_project(session, user, project_id)
    return CurrentFirewallPolicyOut(lookup=await firewall_policy.current(session, user, project))

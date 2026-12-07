"""Which projects a user may see. A user whose role has `view_all_projects` sees every project. Anyone else sees the
projects they have EVER been assigned to: the ones they are assigned to now, and the ones they were assigned to before
(handed over, removed, or the project has since been closed or cancelled), whatever the project's status. A project
outside that set is answered as not found, so its existence is not revealed to someone who was never on it.

Seeing is not changing: only a CURRENT assignment on a project in progress allows a write (`checklist._engineer_write`).
A project an engineer may see but not change is `past` for them (see `relation`)."""

import uuid
from dataclasses import dataclass
from typing import Final, Literal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.errors import not_found
from app.models import Project, ProjectAssignment, User
from app.services.permissions import can

Relation = Literal["active", "past"]
ACTIVE: Final = "active"
PAST: Final = "past"
OPEN_STATUS = "in_progress"


async def sees_all_projects(session: AsyncSession, user: User) -> bool:
    return await can(session, user, "view_all_projects")


@dataclass
class Standing:
    """Where a user stands on each project, from their assignment rows of it: `active` (assigned now, from the LATEST
    row), `handed_over` (the latest row ended by a handover) and `ever` (any row at all, current or ended)."""

    active: set[uuid.UUID]
    handed_over: set[uuid.UUID]
    ever: set[uuid.UUID]


async def standing(session: AsyncSession, user: User) -> Standing:
    rows = await session.execute(select(ProjectAssignment).where(ProjectAssignment.engineer_id == user.id))
    latest: dict[uuid.UUID, ProjectAssignment] = {}
    for row in rows.scalars():
        known = latest.get(row.project_id)
        if known is None or row.assigned_at > known.assigned_at:
            latest[row.project_id] = row
    return Standing(
        active={p for p, r in latest.items() if r.removed_at is None},
        handed_over={p for p, r in latest.items() if r.removed_at is not None and r.handed_over_to is not None},
        ever=set(latest),
    )


async def assigned_project_ids(session: AsyncSession, user: User) -> set[uuid.UUID]:
    """The projects the user is assigned to now (the only ones they may change, while in progress)."""
    return (await standing(session, user)).active


async def visible_project_ids(session: AsyncSession, user: User) -> set[uuid.UUID] | None:
    """None means every project. Otherwise every project the user has ever been assigned to."""
    if await sees_all_projects(session, user):
        return None
    return (await standing(session, user)).ever


def relation(project: Project, active: set[uuid.UUID]) -> Relation:
    """`active` when the user is assigned to the project now and it is in progress; `past` otherwise (view only)."""
    return ACTIVE if project.id in active and project.status == OPEN_STATUS else PAST


async def visible_project(session: AsyncSession, user: User, project_id: uuid.UUID) -> Project:
    project = await session.get(Project, project_id)
    if project is None:
        raise not_found("That project does not exist.")
    visible = await visible_project_ids(session, user)
    if visible is not None and project_id not in visible:
        raise not_found("That project does not exist.")
    return project


def parse_uuid(value: object) -> uuid.UUID | None:
    try:
        return uuid.UUID(str(value))
    except (TypeError, ValueError):
        return None

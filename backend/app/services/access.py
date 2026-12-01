"""Which projects a user may see. A user whose role has `view_all_projects` sees every project; anyone else sees the
projects they are actively assigned to, and the ones handed over to someone else (view only) while those are not closed
or cancelled. A project outside that set is answered as not found, so its existence is not revealed to someone who may
not see it. A handed-over engineer whose project has since been closed or cancelled is refused with 403."""

import uuid
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.errors import forbidden, not_found
from app.models import Project, ProjectAssignment, User
from app.services.permissions import can

# a handed-over engineer's view-only access ends with the project
CLOSED_STATUSES = ("closed", "cancelled")


async def sees_all_projects(session: AsyncSession, user: User) -> bool:
    return await can(session, user, "view_all_projects")


@dataclass
class Standing:
    """Where a user stands on each project, from their LATEST assignment row of it: `active` (assigned now) or
    `handed_over` (the latest row ended by a handover). A plain removal is in neither set: no access."""

    active: set[uuid.UUID]
    handed_over: set[uuid.UUID]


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
    )


async def assigned_project_ids(session: AsyncSession, user: User) -> set[uuid.UUID]:
    """The projects the user is assigned to now (the only ones they may change)."""
    return (await standing(session, user)).active


async def view_only_project_ids(session: AsyncSession, user: User) -> set[uuid.UUID]:
    """The projects handed over from the user that are still open to read: not closed, not cancelled."""
    handed = (await standing(session, user)).handed_over
    if not handed:
        return set()
    rows = await session.execute(
        select(Project.id).where(Project.id.in_(handed), Project.status.not_in(CLOSED_STATUSES))
    )
    return set(rows.scalars())


async def visible_project_ids(session: AsyncSession, user: User) -> set[uuid.UUID] | None:
    """None means every project."""
    if await sees_all_projects(session, user):
        return None
    return await assigned_project_ids(session, user) | await view_only_project_ids(session, user)


async def visible_project(session: AsyncSession, user: User, project_id: uuid.UUID) -> Project:
    project = await session.get(Project, project_id)
    if project is None:
        raise not_found("That project does not exist.")
    visible = await visible_project_ids(session, user)
    if visible is not None and project_id not in visible:
        if project_id in (await standing(session, user)).handed_over:  # handed over, and the project has ended
            raise forbidden("This project is closed, so you can no longer open it.")
        raise not_found("That project does not exist.")
    return project


def parse_uuid(value: object) -> uuid.UUID | None:
    try:
        return uuid.UUID(str(value))
    except (TypeError, ValueError):
        return None

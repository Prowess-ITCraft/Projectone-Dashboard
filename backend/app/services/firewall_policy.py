"""A project's firewall policy sheet (lookup kind "firewall_policy"): preview, save and read, beside the domain lookup
and with the same rules: the Admin (`manage_lookup`) uploads while the project is in progress, every save is a new
version of this kind, the file is kept in `stored_files`, and the audit entry and the alerts carry counts and names of
the file and project only, never anything from inside the table. Parsing and the views are in `domain.firewall_policy`.
"""

import hashlib
import uuid
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.domain import firewall_policy as sheets
from app.errors import AppError
from app.models import Customer, Project, ProjectLookup, StoredFile, User
from app.schemas.common import FirewallPolicyOut, FirewallPolicyTableOut
from app.services import audit
from app.services.assignments import active_for_projects
from app.services.checklist import lock_open_project
from app.services.lookups import MEDIA_TYPES, _clean_name, _latest, _read
from app.services.notifications import notify
from app.services.permissions import can, require

KIND = sheets.KIND


async def _need_admin(session: AsyncSession, user: User) -> None:
    await require(session, user, "manage_lookup", "Only an Admin can upload the firewall lookup table.")


def _table_out(table: dict[str, Any], warnings: list[dict[str, str]]) -> dict[str, Any]:
    return {
        "customer_name": table["customer_name"],
        "location": table["location"],
        "counts": sheets.counts(table),
        "warnings": warnings,
        "views": sheets.views(table),
        "details": sheets.details(table),
    }


async def preview(session: AsyncSession, user: User, name: str, content_b64: str) -> FirewallPolicyTableOut:
    """What saving this file would give. Nothing is stored."""
    await _need_admin(session, user)
    _, _, table = await _read(name, content_b64, sheets.parse)
    return FirewallPolicyTableOut.model_validate(_table_out(table, sheets.warnings(table)))


async def current(session: AsyncSession, user: User, project: Project) -> FirewallPolicyOut | None:
    """The newest version, or None before any upload. The caller has already checked that the user may see the
    project (`visible_project`)."""
    row = await _latest(session, project.id, KIND)
    if row is None:
        return None
    file = await session.get(StoredFile, row.file_id)
    uploader = await session.get(User, row.uploaded_by)
    warnings = row.warnings if await can(session, user, "manage_lookup") else []
    return FirewallPolicyOut.model_validate(
        {
            **_table_out(row.parsed, warnings),
            "version": row.version,
            "file_name": file.name if file else "",
            "uploaded_by_name": uploader.full_name if uploader else "",
            "uploaded_at": row.uploaded_at,
        }
    )


async def save(session: AsyncSession, user: User, project: Project, name: str, content_b64: str) -> FirewallPolicyOut:
    """Reads the uploaded file again (a preview is never trusted) and stores it as the next version of this kind."""
    await _need_admin(session, user)
    content, kind, table = await _read(name, content_b64, sheets.parse)
    # the project row lock also means two uploads cannot take the same version number
    await lock_open_project(session, project)
    before = await _latest(session, project.id, KIND)
    version = before.version + 1 if before else 1
    name = _clean_name(name)
    file = StoredFile(
        id=uuid.uuid4(),
        project_id=project.id,
        name=name,
        media_type=MEDIA_TYPES[kind],
        size=len(content),
        sha256=hashlib.sha256(content).hexdigest(),
        content=content,
    )
    session.add(file)
    await session.flush()
    warnings = sheets.warnings(table)
    session.add(
        ProjectLookup(
            id=uuid.uuid4(),
            project_id=project.id,
            kind=KIND,
            version=version,
            file_id=file.id,
            parsed=table,
            warnings=warnings,
            uploaded_by=user.id,
        )
    )
    await session.flush()
    await audit.record(
        session,
        actor=user,
        action="lookup_uploaded",
        subject_type="project",
        subject_id=str(project.id),
        subject_label=name,
        details={
            "projectId": str(project.id),
            "actor": audit.actor_details(user),
            "lookupKind": KIND,
            "fileName": name,
            "fileType": kind,
            "version": version,
            "counts": {**sheets.counts(table), "warnings": len(warnings)},
        },
    )
    await _alert(session, project, version)
    saved = await current(session, user, project)
    if saved is None:  # not reachable: the row was just written
        raise AppError("not_saved", "The firewall lookup table could not be saved.", status=500)
    return saved


async def _alert(session: AsyncSession, project: Project, version: int) -> None:
    """Tells the engineers assigned to the project now, and nobody else."""
    customer = await session.get(Customer, project.customer_id)
    label = f"{project.number}, {customer.name}" if customer else project.number
    title = "Firewall policy sheet added" if version == 1 else "Firewall policy sheet updated"
    for assigned in await active_for_projects(session, {project.id}):
        notify(
            session,
            user_id=assigned.engineer_id,
            type="lookup_added" if version == 1 else "lookup_updated",
            title=title,
            message=f"{title} for {label}",
            project_id=project.id,
        )

"""A project's lookup sheet: preview, save and read. Parsing is in `domain.lookup`.

The Admin (`manage_lookup`) uploads at any time while the project is in progress, whatever the state of its
checklists; nothing here creates or changes a step. Every save is a new version. The audit entry and the alerts carry
counts and names of the file and project only, never anything from inside the table, and nothing is logged.
"""

import asyncio
import base64
import binascii
import hashlib
import uuid
from collections.abc import Callable
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain import lookup as sheets
from app.errors import AppError
from app.models import Customer, Project, ProjectLookup, StoredFile, User
from app.schemas.common import LookupOut, LookupTableOut
from app.services import audit
from app.services.assignments import active_for_projects
from app.services.checklist import lock_open_project
from app.services.notifications import notify
from app.services.permissions import can, require

DOMAIN = "domain"
MEDIA_TYPES = {
    "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "csv": "text/csv",
}


async def _need_admin(session: AsyncSession, user: User) -> None:
    await require(session, user, "manage_lookup", "Only an Admin can upload the server lookup table.")


def _clean_name(name: str) -> str:
    return "".join(c for c in name if c.isprintable() and c not in "/\\").strip()[:200] or "lookup"


async def _read(
    name: str, content_b64: str, parse: Callable[[str, bytes], tuple[str, dict[str, Any]]] = sheets.parse
) -> tuple[bytes, str, dict[str, Any]]:
    # the encoded text is about a third larger than the file; refuse an oversized one before decoding it
    if len(content_b64) > sheets.MAX_BYTES * 4 // 3 + 8:
        raise AppError("file_too_large", "This file is larger than 5 MB.", status=413)
    try:
        content = base64.b64decode(content_b64, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise AppError("invalid_file", "The file could not be read.", status=400) from exc
    try:
        # reading a large sheet takes a while, so not on the event loop
        kind, table = await asyncio.to_thread(parse, name, content)
        return content, kind, table
    except sheets.LookupFileError as exc:
        raise AppError(exc.code, exc.message, status=exc.status) from None


def _table_out(table: dict[str, Any], warnings: list[dict[str, str]]) -> dict[str, Any]:
    return {
        "customer_name": table["customer_name"],
        "location": table["location"],
        "counts": sheets.counts(table),
        "warnings": warnings,
        "views": sheets.views(table),
    }


async def preview(session: AsyncSession, user: User, name: str, content_b64: str) -> LookupTableOut:
    """What saving this file would give. Nothing is stored."""
    await _need_admin(session, user)
    _, _, table = await _read(name, content_b64)
    return LookupTableOut.model_validate(_table_out(table, sheets.warnings(table)))


async def _latest(session: AsyncSession, project_id: uuid.UUID, kind: str = DOMAIN) -> ProjectLookup | None:
    return (
        await session.execute(
            select(ProjectLookup)
            .where(ProjectLookup.project_id == project_id, ProjectLookup.kind == kind)
            .order_by(ProjectLookup.version.desc())
            .limit(1)
        )
    ).scalar_one_or_none()


async def current(session: AsyncSession, user: User, project: Project) -> LookupOut | None:
    """The newest version, or None before any upload. The caller has already checked that the user may see the
    project (`visible_project`)."""
    row = await _latest(session, project.id)
    if row is None:
        return None
    file = await session.get(StoredFile, row.file_id)
    uploader = await session.get(User, row.uploaded_by)
    warnings = row.warnings if await can(session, user, "manage_lookup") else []
    return LookupOut.model_validate(
        {
            **_table_out(row.parsed, warnings),
            "version": row.version,
            "file_name": file.name if file else "",
            "uploaded_by_name": uploader.full_name if uploader else "",
            "uploaded_at": row.uploaded_at,
        }
    )


async def save(session: AsyncSession, user: User, project: Project, name: str, content_b64: str) -> LookupOut:
    """Reads the uploaded file again (a preview is never trusted) and stores it as the next version."""
    await _need_admin(session, user)
    content, kind, table = await _read(name, content_b64)
    # the project row lock also means two uploads cannot take the same version number
    await lock_open_project(session, project)
    before = await _latest(session, project.id)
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
            kind=DOMAIN,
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
            "fileName": name,
            "fileType": kind,
            "version": version,
            "counts": {**sheets.counts(table), "warnings": len(warnings)},
        },
    )
    await _alert(session, project, version)
    saved = await current(session, user, project)
    if saved is None:  # not reachable: the row was just written
        raise AppError("not_saved", "The server lookup table could not be saved.", status=500)
    return saved


async def _alert(session: AsyncSession, project: Project, version: int) -> None:
    """Tells the engineers assigned to the project now, and nobody else."""
    customer = await session.get(Customer, project.customer_id)
    label = f"{project.number}, {customer.name}" if customer else project.number
    title = "Lookup table added" if version == 1 else "Lookup table updated"
    for assigned in await active_for_projects(session, {project.id}):
        notify(
            session,
            user_id=assigned.engineer_id,
            type="lookup_added" if version == 1 else "lookup_updated",
            title=title,
            message=f"{title} for {label}",
            project_id=project.id,
        )

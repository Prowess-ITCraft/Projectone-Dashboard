"""SOP step sets: sets, their versions and their steps (ADR 0007).

Rules, all enforced here:
- Steps are added, edited, reordered and deleted in a draft version only. A published version is read only.
- A set has at most one draft at a time, and versions are numbered 1, 2, 3 in the order they are created.
- The newest published version of a set is the one used.
- `resolve` picks the published set for an exact module type and work type, else the published general set (module
  type NULL) for that work type.

Nothing here knows about a project's checklist, its evidence or its step states. The checklist reads SOPs through
`resolve` only.
"""

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import ColumnElement, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain import step_settings
from app.errors import AppError, not_found
from app.models import SopSet, SopStep, SopVersion, User
from app.services import audit
from app.services.permissions import require

PHASES = ("installation", "configuration")
WORK_TYPES = ("new", "existing")
DRAFT, PUBLISHED = "draft", "published"
MANAGE = "manage_sop"
EDITABLE = ("title", "instructions", "evidence_required", "evidence_hint", "params", "phase")


@dataclass(frozen=True)
class ResolvedSop:
    sop_set: SopSet
    version: SopVersion
    steps: list[SopStep]  # in the order they are done: by phase, then position


async def _need_admin(session: AsyncSession, user: User) -> None:
    await require(session, user, MANAGE, "Only an Admin can manage SOPs.")


def _order(step: SopStep) -> tuple[int, int]:
    return (PHASES.index(step.phase), step.position)


async def _note(
    session: AsyncSession,
    user: User,
    action: str,
    sop_set: SopSet,
    label: str,
    details: dict[str, Any] | None = None,
) -> None:
    await audit.record(
        session,
        actor=user,
        action=action,
        subject_type="sop_set",
        subject_id=str(sop_set.id),
        subject_label=label,
        details={**(details or {}), "key": sop_set.key, "actor": audit.actor_details(user)},
    )


# reads


async def get_set(session: AsyncSession, set_id: uuid.UUID) -> SopSet:
    found = await session.get(SopSet, set_id)
    if found is None:
        raise not_found("That SOP set does not exist.")
    return found


async def get_version(session: AsyncSession, version_id: uuid.UUID) -> SopVersion:
    found = await session.get(SopVersion, version_id)
    if found is None:
        raise not_found("That SOP version does not exist.")
    return found


async def list_sets(session: AsyncSession, user: User) -> list[SopSet]:
    await _need_admin(session, user)
    rows = await session.execute(select(SopSet).order_by(SopSet.name, SopSet.key))
    return list(rows.scalars())


async def list_versions(session: AsyncSession, user: User, set_id: uuid.UUID) -> list[SopVersion]:
    await _need_admin(session, user)
    await get_set(session, set_id)
    rows = await session.execute(
        select(SopVersion).where(SopVersion.sop_set_id == set_id).order_by(SopVersion.version.desc())
    )
    return list(rows.scalars())


async def steps_of(session: AsyncSession, version_id: uuid.UUID) -> list[SopStep]:
    rows = await session.execute(select(SopStep).where(SopStep.version_id == version_id))
    return sorted(rows.scalars(), key=_order)


async def list_steps(session: AsyncSession, user: User, set_id: uuid.UUID, version_id: uuid.UUID) -> list[SopStep]:
    await _need_admin(session, user)
    version = await get_version(session, version_id)
    if version.sop_set_id != set_id:
        raise not_found("That SOP version does not exist.")
    return await steps_of(session, version_id)


async def _published_in(session: AsyncSession, where: ColumnElement[bool]) -> ResolvedSop | None:
    """The newest published version across the sets matching `where`."""
    row = (
        await session.execute(
            select(SopSet, SopVersion)
            .join(SopVersion, SopVersion.sop_set_id == SopSet.id)
            .where(where, SopVersion.status == PUBLISHED)
            .order_by(SopVersion.published_at.desc(), SopVersion.version.desc())
            .limit(1)
        )
    ).first()
    if row is None:
        return None
    sop_set, version = row
    return ResolvedSop(sop_set=sop_set, version=version, steps=await steps_of(session, version.id))


async def resolve(
    session: AsyncSession, module_type: str | None, work_type: str, *, general_fallback: bool = True
) -> ResolvedSop | None:
    """The published SOP for this module type and work type, else the published general SOP for the work type, else
    None (with `general_fallback` False, None as soon as the module type has no set of its own). A set that has no
    published version yet is never chosen."""
    if module_type is not None:
        exact = await _published_in(session, (SopSet.module_type == module_type) & (SopSet.work_type == work_type))
        if exact is not None:
            return exact
    if not general_fallback:
        return None
    return await _published_in(session, SopSet.module_type.is_(None) & (SopSet.work_type == work_type))


# writes


def _check_work_type(work_type: str) -> None:
    if work_type not in WORK_TYPES:
        raise AppError("invalid_work_type", "The work type must be new or existing.", status=400)


def _check_phase(phase: str) -> None:
    if phase not in PHASES:
        raise AppError("invalid_phase", "The phase must be installation or configuration.", status=400)


def _check_title(title: str) -> str:
    title = title.strip()
    if not title or len(title) > 300:
        raise AppError("invalid_title", "A step title must be 1 to 300 characters.", status=400)
    return title


async def create_set(
    session: AsyncSession, user: User, *, key: str, name: str, module_type: str | None, work_type: str
) -> SopSet:
    await _need_admin(session, user)
    _check_work_type(work_type)
    key, name = key.strip(), name.strip()
    if not key or not name:
        raise AppError("invalid_set", "A SOP set needs a key and a name.", status=400)
    if (await session.execute(select(SopSet.id).where(SopSet.key == key))).first() is not None:
        raise AppError("sop_set_exists", "A SOP set with that key already exists.", status=409)
    sop_set = SopSet(id=uuid.uuid4(), key=key, name=name, module_type=module_type or None, work_type=work_type)
    session.add(sop_set)
    await session.flush()
    await _note(session, user, "sop_set_created", sop_set, name)
    return sop_set


async def create_draft(session: AsyncSession, user: User, set_id: uuid.UUID) -> SopVersion:
    await _need_admin(session, user)
    sop_set = (await session.execute(select(SopSet).where(SopSet.id == set_id).with_for_update())).scalar_one_or_none()
    if sop_set is None:
        raise not_found("That SOP set does not exist.")
    open_draft = (
        await session.execute(select(SopVersion.id).where(SopVersion.sop_set_id == set_id, SopVersion.status == DRAFT))
    ).first()
    if open_draft is not None:
        raise AppError("draft_exists", "This SOP set already has a draft. Publish it first.", status=409)
    last = (
        await session.execute(select(func.max(SopVersion.version)).where(SopVersion.sop_set_id == set_id))
    ).scalar_one()
    version = SopVersion(id=uuid.uuid4(), sop_set_id=set_id, version=(last or 0) + 1, status=DRAFT)
    session.add(version)
    await session.flush()
    await _note(session, user, "sop_draft_created", sop_set, sop_set.name, {"version": version.version})
    return version


async def _draft(session: AsyncSession, version_id: uuid.UUID) -> tuple[SopSet, SopVersion]:
    """The version, locked for the change, and refused if it is published."""
    version = (
        await session.execute(select(SopVersion).where(SopVersion.id == version_id).with_for_update())
    ).scalar_one_or_none()
    if version is None:
        raise not_found("That SOP version does not exist.")
    if version.status != DRAFT:
        raise AppError(
            "version_published",
            "A published version cannot be changed.",
            status=409,
            reason="Create a new draft to make changes.",
        )
    return await get_set(session, version.sop_set_id), version


async def _next_position(session: AsyncSession, version_id: uuid.UUID, phase: str) -> int:
    last = (
        await session.execute(
            select(func.max(SopStep.position)).where(SopStep.version_id == version_id, SopStep.phase == phase)
        )
    ).scalar_one()
    return (last or 0) + 1


async def _step_of(session: AsyncSession, version_id: uuid.UUID, step_id: uuid.UUID) -> SopStep:
    step = await session.get(SopStep, step_id)
    if step is None or step.version_id != version_id:
        raise not_found("That step does not exist.")
    return step


async def add_step(
    session: AsyncSession,
    user: User,
    version_id: uuid.UUID,
    *,
    phase: str,
    title: str,
    instructions: str = "",
    evidence_required: bool = True,
    evidence_hint: str = "",
    params: dict[str, Any] | None = None,
) -> SopStep:
    await _need_admin(session, user)
    sop_set, version = await _draft(session, version_id)
    _check_phase(phase)
    step = SopStep(
        id=uuid.uuid4(),
        version_id=version_id,
        phase=phase,
        position=await _next_position(session, version_id, phase),
        title=_check_title(title),
        instructions=instructions,
        evidence_required=evidence_required,
        evidence_hint=evidence_hint,
        params=params or {},
    )
    session.add(step)
    await session.flush()
    await _note(session, user, "sop_step_added", sop_set, step.title, {"version": version.version})
    return step


async def edit_step(
    session: AsyncSession, user: User, version_id: uuid.UUID, step_id: uuid.UUID, changes: dict[str, Any]
) -> SopStep:
    """Changes the named fields of a step in a draft. Moving a step to another phase puts it last in that phase."""
    await _need_admin(session, user)
    sop_set, version = await _draft(session, version_id)
    step = await _step_of(session, version_id, step_id)
    unknown = set(changes) - set(EDITABLE)
    if unknown:
        raise AppError("invalid_step", f"These fields cannot be edited: {', '.join(sorted(unknown))}.", status=400)
    if "phase" in changes and changes["phase"] != step.phase:
        _check_phase(changes["phase"])
        step.phase, step.position = changes["phase"], await _next_position(session, version_id, changes["phase"])
    if "title" in changes:
        step.title = _check_title(changes["title"])
    for field in ("instructions", "evidence_required", "evidence_hint", "params"):
        if field in changes:
            setattr(step, field, changes[field])
    await session.flush()
    await _note(session, user, "sop_step_edited", sop_set, step.title, {"version": version.version})
    return step


async def delete_step(session: AsyncSession, user: User, version_id: uuid.UUID, step_id: uuid.UUID) -> None:
    await _need_admin(session, user)
    sop_set, version = await _draft(session, version_id)
    step = await _step_of(session, version_id, step_id)
    title = step.title
    await session.delete(step)
    await session.flush()
    seen: dict[str, int] = {}
    for s in await steps_of(session, version_id):  # close the gap so positions stay 1..n in each phase
        seen[s.phase] = seen.get(s.phase, 0) + 1
        s.position = seen[s.phase]
    await session.flush()
    await _note(session, user, "sop_step_deleted", sop_set, title, {"version": version.version})


async def reorder(session: AsyncSession, user: User, version_id: uuid.UUID, step_ids: list[uuid.UUID]) -> None:
    """Sets the order of the steps within each phase to the order given; every step must be listed once."""
    await _need_admin(session, user)
    sop_set, version = await _draft(session, version_id)
    steps = await steps_of(session, version_id)
    if sorted(step_ids) != sorted(s.id for s in steps):
        raise AppError("invalid_order", "List every step of the version exactly once.", status=400)
    by_id = {s.id: s for s in steps}
    seen: dict[str, int] = {}
    for step_id in step_ids:
        step = by_id[step_id]
        seen[step.phase] = seen.get(step.phase, 0) + 1
        step.position = seen[step.phase]
    await session.flush()
    await _note(session, user, "sop_steps_reordered", sop_set, sop_set.name, {"version": version.version})


async def publish(session: AsyncSession, user: User, version_id: uuid.UUID) -> SopVersion:
    """Makes a draft the version that new checklists use. From then on it is read only."""
    await _need_admin(session, user)
    sop_set, version = await _draft(session, version_id)
    if not await steps_of(session, version_id):
        raise AppError("empty_version", "Add at least one step before publishing.", status=409)
    version.status, version.published_at, version.published_by = PUBLISHED, datetime.now(UTC), user.id
    await session.flush()
    await _note(session, user, "sop_published", sop_set, sop_set.name, {"version": version.version})
    return version


def _title_key(title: str) -> str:
    return title.strip().casefold()


def _by_title(steps: list[tuple[str, dict[str, Any], str]]) -> dict[str, dict[str, Any]]:
    """The params of one version's steps, under each step's title and its old titles."""
    titles = {_title_key(title) for title, _, _ in steps}
    found: dict[str, dict[str, Any]] = {}
    for title, params, hint in steps:
        if not params:
            continue
        entry = {**params, "_hint": hint}
        found[_title_key(title)] = entry
        for alias in step_settings.aliases_of(params):
            if _title_key(alias) not in titles:
                found[_title_key(alias)] = entry
    return found


async def live_params(
    session: AsyncSession, version_ids: set[uuid.UUID]
) -> dict[tuple[uuid.UUID, str], dict[str, Any]]:
    """The params of checklist steps as they are NOW: from the step of the same title (trimmed, any case) in the newest
    published version of the step's SOP set, whatever version the checklist was copied from. A step also answers to the
    old titles in its `title_aliases`; a title always wins over another step's alias. Keyed by (the copied version, the
    title or alias); use `params_of`. Each also carries that step's evidence hint under `_hint`. One query for the
    steps of each set."""
    if not version_ids:
        return {}
    rows = await session.execute(select(SopVersion.id, SopVersion.sop_set_id).where(SopVersion.id.in_(version_ids)))
    set_of = {version_id: set_id for version_id, set_id in rows.all()}
    by_set: dict[uuid.UUID, dict[str, dict[str, Any]]] = {}
    for set_id in set(set_of.values()):
        newest = (
            select(SopVersion.id)
            .where(SopVersion.sop_set_id == set_id, SopVersion.status == PUBLISHED)
            .order_by(SopVersion.version.desc())
            .limit(1)
            .scalar_subquery()
        )
        steps = await session.execute(
            select(SopStep.title, SopStep.params, SopStep.evidence_hint).where(SopStep.version_id == newest)
        )
        by_set[set_id] = _by_title([(title, params, hint) for title, params, hint in steps.all()])
    return {
        (version_id, title): params for version_id, set_id in set_of.items() for title, params in by_set[set_id].items()
    }


def params_of(
    live: dict[tuple[uuid.UUID, str], dict[str, Any]], version_id: uuid.UUID | None, title: str
) -> dict[str, Any]:
    return {} if version_id is None else live.get((version_id, _title_key(title)), {})

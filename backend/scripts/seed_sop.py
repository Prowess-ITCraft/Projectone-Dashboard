"""Loads the SOP sets as data: for each file one set, one published version, the steps in the order listed. The step
lists live in scripts/data, not in application code: sop_general_installation.json (the general fallback, plain titles,
one phase for the whole set) and sop_server_new.json (the server module, each step an object with its own phase,
evidence hint and params), and sop_server_reconfiguration.json (the server module for an existing server).
sop_firewall_fortigate_new.json, sop_firewall_sophos_new.json and sop_nas_new.json are the firewall (one set for
each brand) and the NAS module.

A step of the reconfiguration file can say {"ref": "<title>", "params": {...}} instead of repeating a step of
sop_server_new.json: the title, phase, evidence hint and params are then read from that file when the set is
seeded, and the extra params are added on top. So the steps both sets share are written once. The file pins the
version it was written against ("based_on"); seeding stops with an error when sop_server_new.json has moved on, so
the reconfiguration set is reviewed and given a new version at the same time.

Run from the backend folder after `alembic upgrade head`:

    .venv/Scripts/python scripts/seed_sop.py

Settings (from the environment or backend/.env): DATABASE_URL, the database to seed.

Running it again changes nothing. When a set already exists and the file has a HIGHER version than the newest stored
one, that version is added as published; otherwise no version is added. The one change made to a stored version: when
it has the same number as the file's and was published by this script, an evidence hint that differs from the file's
is updated, and nothing else. Versions an Admin published and project checklists are never changed.
"""

import asyncio
import copy
import json
import os
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

BACKEND = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND))

from app.config import get_settings  # noqa: E402
from app.db import create_database  # noqa: E402
from app.models import SopSet, SopStep, SopVersion  # noqa: E402
from app.services import audit  # noqa: E402

DEFINITIONS = BACKEND / "scripts" / "data"
DEFAULT_FILES = (
    "sop_general_installation.json",
    "sop_server_new.json",
    "sop_server_reconfiguration.json",
    "sop_firewall_fortigate_new.json",
    "sop_firewall_sophos_new.json",
    "sop_nas_new.json",
)


def load_definition(path: Path) -> dict[str, Any]:
    data: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    return data


def resolve_definition(definition: dict[str, Any], directory: Path = DEFINITIONS) -> dict[str, Any]:
    """The definition with every {"ref": title} step replaced by that step of the file named in `based_on`, plus the
    extra params. A definition with no reference is returned as it is."""
    entries = definition["steps"]
    if not any(isinstance(e, dict) and "ref" in e for e in entries):
        return definition
    based = definition["based_on"]
    source = load_definition(directory / based["file"])
    if source["version"] != based["version"]:
        raise ValueError(
            f"{definition['key']} was written against {based['file']} version {based['version']}, which is now "
            f"version {source['version']}. Review the shared steps, then change based_on and the version."
        )
    by_title = {e["title"]: e for e in source["steps"] if isinstance(e, dict)}
    steps: list[Any] = []
    for entry in entries:
        if not (isinstance(entry, dict) and "ref" in entry):
            steps.append(entry)
            continue
        original = by_title.get(entry["ref"])
        if original is None:
            raise ValueError(f"{definition['key']} refers to a step that {based['file']} does not have: {entry['ref']}")
        step = copy.deepcopy(original)
        step["params"] = {**step.get("params", {}), **entry.get("params", {})}
        steps.append(step)
    return {**definition, "steps": steps}


def load_env(path: Path) -> None:
    """Reads KEY=VALUE lines from a local .env into the environment, without overriding what is already set."""
    if not path.exists():
        return
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip("'\""))


async def _update_hints(session: AsyncSession, sop_set: SopSet, definition: dict[str, Any]) -> None:
    """Brings the evidence hints of the stored version with the file's number into line with the file, if this script
    published it (an Admin's version has `published_by` set). Steps are matched by phase and title."""
    version = (
        await session.execute(
            select(SopVersion).where(
                SopVersion.sop_set_id == sop_set.id,
                SopVersion.version == definition["version"],
                SopVersion.status == "published",
                SopVersion.published_by.is_(None),
            )
        )
    ).scalar_one_or_none()
    if version is None:
        return
    wanted = {
        (entry.get("phase", definition.get("phase", "installation")), entry["title"]): entry.get("evidence_hint", "")
        for entry in definition["steps"]
        if isinstance(entry, dict)
    }
    stored = (await session.execute(select(SopStep).where(SopStep.version_id == version.id))).scalars()
    changed = 0
    for step in stored:
        hint = wanted.get((step.phase, step.title))
        if hint is not None and step.evidence_hint != hint:
            step.evidence_hint = hint
            changed += 1
    if changed:
        await session.flush()
        await audit.record(
            session,
            actor=None,
            action="sop_hints_updated",
            subject_type="sop_set",
            subject_id=str(sop_set.id),
            subject_label=sop_set.name,
            details={"key": sop_set.key, "version": version.version, "steps": changed},
        )


async def seed_set(session: AsyncSession, definition: dict[str, Any]) -> bool:
    """Creates the set, or adds a higher version to an existing one, published, with its steps. Returns False,
    adding nothing, when the file's version is not higher than the newest stored one (hints may then be updated)."""
    definition = resolve_definition(definition)
    sop_set = (await session.execute(select(SopSet).where(SopSet.key == definition["key"]))).scalar_one_or_none()
    if sop_set is None:
        sop_set = SopSet(
            key=definition["key"],
            name=definition["name"],
            module_type=definition["module_type"],
            work_type=definition["work_type"],
        )
        session.add(sop_set)
        await session.flush()
    else:
        newest = (
            await session.execute(select(func.max(SopVersion.version)).where(SopVersion.sop_set_id == sop_set.id))
        ).scalar_one()
        if newest is not None and definition["version"] <= newest:
            await _update_hints(session, sop_set, definition)
            return False
    version = SopVersion(
        sop_set_id=sop_set.id, version=definition["version"], status="published", published_at=datetime.now(UTC)
    )
    session.add(version)
    await session.flush()
    placed: dict[str, int] = {}  # positions run 1..n inside each phase
    for entry in definition["steps"]:
        # a step is a plain title (the phase and evidence rule come from the set) or an object that says its own
        step = {"title": entry} if isinstance(entry, str) else entry
        phase = step.get("phase", definition.get("phase", "installation"))
        placed[phase] = placed.get(phase, 0) + 1
        session.add(
            SopStep(
                version_id=version.id,
                phase=phase,
                position=placed[phase],
                title=step["title"],
                evidence_required=step.get("evidence_required", definition.get("evidence_required", True)),
                evidence_hint=step.get("evidence_hint", ""),
                params=step.get("params", {}),
            )
        )
    await session.flush()
    await audit.record(
        session,
        actor=None,
        action="sop_seeded",
        subject_type="sop_set",
        subject_id=str(sop_set.id),
        subject_label=sop_set.name,
        details={"key": sop_set.key, "version": version.version, "steps": len(definition["steps"])},
    )
    return True


async def seed(database_url: str, definitions: list[dict[str, Any]]) -> list[tuple[str, bool]]:
    database = create_database(database_url)
    try:
        async with database.sessions() as session, session.begin():
            return [(d["key"], await seed_set(session, d)) for d in definitions]
    finally:
        await database.engine.dispose()


def main() -> int:
    load_env(BACKEND / ".env")
    definitions = [load_definition(DEFINITIONS / name) for name in DEFAULT_FILES]
    results = asyncio.run(seed(os.environ.get("DATABASE_URL") or get_settings().database_url, definitions))
    for key, created in results:
        print(f"{'added ' if created else 'exists'}  {key}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

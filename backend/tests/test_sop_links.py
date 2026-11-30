"""Deleting SOP rows never touches the checklists copied from them: the two links are cleared (ADR 0007)."""

from typing import Any

from sqlalchemy import delete

from app.db import Database
from app.models import SopSet, SopVersion
from tests.conftest import Clients
from tests.test_accounts_and_access import create_project, make_user, signed_in
from tests.test_sop import GENERAL, published_set, user_of


async def test_deleting_an_sop_version_or_set_leaves_the_copied_steps_with_the_links_cleared(
    make_client: Clients, database: Database
) -> None:
    await make_user(database, "admin@test.com", "admin")
    admin = await signed_in(make_client, "admin@test.com")
    admin_user = await user_of(database, "admin@test.com")
    by_version = await create_project(admin, "PRJ-2026-0001", "Acme Ltd")
    by_set = await create_project(admin, "PRJ-2026-0002", "Beta Ltd")
    _, version_id = await published_set(database, admin_user, "first", titles=("A", "B"))
    other_set, _ = await published_set(database, admin_user, "second", module_type="backup", titles=("C", "D", "E"))
    assert (await admin.post(f"/projects/{by_version}/checklist/generate", json=GENERAL)).status_code == 201
    backup = {"module_type": "backup", "work_type": "new"}
    assert (await admin.post(f"/projects/{by_set}/checklist/generate", json=backup)).status_code == 201

    async def copies(project: str) -> list[dict[str, Any]]:
        steps: list[dict[str, Any]] = (await admin.get(f"/projects/{project}/checklist")).json()["steps"]
        return steps

    linked = await copies(by_version)
    assert all(s["sop_version_id"] and s["sop_step_id"] for s in linked)
    async with database.sessions() as session, session.begin():
        await session.execute(delete(SopVersion).where(SopVersion.id == version_id))  # takes its steps with it
    after = await copies(by_version)
    assert [(s["id"], s["title"], s["state"]) for s in after] == [(s["id"], s["title"], s["state"]) for s in linked]
    assert all(s["sop_version_id"] is None and s["sop_step_id"] is None for s in after)

    async with database.sessions() as session, session.begin():
        await session.execute(delete(SopSet).where(SopSet.id == other_set))  # the set, its versions and steps
    gone = await copies(by_set)
    assert [s["title"] for s in gone] == ["C", "D", "E"]
    assert all(s["sop_version_id"] is None and s["sop_step_id"] is None for s in gone)

"""A project that is not in progress (on hold, cancelled or closed) cannot have its checklist changed, by an Admin or
an engineer. Reading it still works. The refusal is the same one the record store gives."""

import uuid

import httpx
import pytest
from sqlalchemy import update

from app.db import Database
from app.models import Project
from tests.test_checklist import World, world  # noqa: F401  (the fixture)

LOCKED = ["on_hold", "cancelled", "closed"]


async def set_status(database: Database, project: str, status: str) -> None:
    async with database.sessions() as session, session.begin():
        await session.execute(update(Project).where(Project.id == uuid.UUID(project)).values(status=status))


def assert_locked(response: httpx.Response) -> None:
    assert response.status_code == 409, response.text
    body = response.json()
    assert body["code"] == "project_locked"
    assert body["message"] == "This project is not in progress, so it cannot be changed."


@pytest.mark.parametrize("status", LOCKED)
async def test_an_admin_structure_change_is_refused(world: World, database: Database, status: str) -> None:  # noqa: F811
    first = world.steps[0]
    before = await world.checklist(world.admin)
    await set_status(database, world.project, status)
    for response in (
        await world.admin.post(world.url("/steps"), json={"phase": "installation", "title": "Late"}),
        await world.admin.patch(world.url(f"/steps/{first}"), json={"title": "Renamed"}),
        await world.admin.put(world.url("/order"), json={"step_ids": list(reversed(world.steps))}),
        await world.admin.post(world.url(f"/steps/{first}/reset")),
        await world.admin.post(world.url(f"/steps/{first}/force-complete")),
        await world.admin.delete(world.url(f"/steps/{first}")),
    ):
        assert_locked(response)
    assert await world.checklist(world.admin) == before  # reads still work, and nothing changed
    assert (await world.admin.get(world.url("/export.csv"))).status_code == 200


@pytest.mark.parametrize("status", LOCKED)
async def test_an_engineer_step_action_is_refused(world: World, database: Database, status: str) -> None:  # noqa: F811
    assert (await world.tick(0)).status_code == 204  # awaiting evidence while the project is in progress
    before = await world.checklist()
    await set_status(database, world.project, status)
    assert_locked(await world.tick(0))  # finishing it
    assert_locked(await world.eng.post(world.url(f"/steps/{world.steps[0]}/untick")))
    assert await world.checklist() == before


@pytest.mark.parametrize("status", LOCKED)
async def test_evidence_cannot_be_added_or_removed(world: World, database: Database, status: str) -> None:  # noqa: F811
    assert (await world.tick(0)).status_code == 204
    assert (await world.evidence(0)).status_code == 204
    evidence_id = (await world.checklist())[0]["evidence"][0]["id"]
    await set_status(database, world.project, status)
    assert_locked(await world.evidence(0, "second.png"))
    assert_locked(await world.eng.delete(world.url(f"/steps/{world.steps[0]}/evidence/{evidence_id}")))
    assert [e["id"] for e in (await world.checklist())[0]["evidence"]] == [evidence_id]
    assert (await world.eng.get(world.url(f"/evidence/{evidence_id}/content"))).status_code == 200


@pytest.mark.parametrize("status", LOCKED)
async def test_a_comment_is_refused(world: World, database: Database, status: str) -> None:  # noqa: F811
    url = world.url(f"/steps/{world.steps[0]}/comments")
    assert (await world.eng.post(url, json={"body": "before"})).status_code == 204
    await set_status(database, world.project, status)
    assert_locked(await world.eng.post(url, json={"body": "after"}))
    assert [c["body"] for c in (await world.checklist())[0]["comments"]] == ["before"]

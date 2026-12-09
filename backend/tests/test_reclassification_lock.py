"""Reopening a confirmed classification removes its modules, so the server decides what happens to the checklists made
for them: none, nothing to do; drafts only, they are discarded with the reopen; a published one, the reopen is refused
(409). The rules run in the browser, so these tests send the same writes the browser sends (customer XXXXXX, dummy)."""

import uuid
from typing import Any

import httpx
from sqlalchemy import func, select

from app.models import AuditLog, ChecklistStep, ProjectChecklist
from tests.test_checklist_drafts import Desk, desk, set_status  # noqa: F401
from tests.test_hyperv_choice import generate, seed_all_versions
from tests.test_lookups import Office, office  # noqa: F401

CONFIRMED = {"at": 1, "by": "Admin", "role": "admin"}


async def stored_project(d: Desk) -> dict[str, Any]:
    data: dict[str, Any] = (await d.admin.get(f"/store/projects/{d.project}")).json()
    return data


async def batch(client: httpx.AsyncClient, ops: list[dict[str, Any]]) -> httpx.Response:
    return await client.post("/store/batch", json={"ops": ops})


async def confirm(d: Desk, *refs: str) -> None:
    """The project is confirmed through intake and classification, with these module records."""
    project = {**(await stored_project(d)), "intake": CONFIRMED, "classify": CONFIRMED}
    ops = [{"op": "put", "store": "projects", "id": d.project, "data": project}]
    for ref in refs:
        ent = f"ent-{ref}"
        data = {"id": ent, "projectId": d.project, "moduleId": ref}
        ops.append({"op": "put", "store": "entitlements", "id": ent, "data": data})
    assert (await batch(d.admin, ops)).status_code == 204


async def reopen(d: Desk, *refs: str, only: str = "classify") -> httpx.Response:
    """What the browser sends to reopen: the project without its confirmation, and its modules deleted."""
    project = await stored_project(d)
    project["classify"] = None
    if only == "intake":
        project["intake"] = None
    ops: list[dict[str, Any]] = [{"op": "put", "store": "projects", "id": d.project, "data": project}]
    for ref in refs:
        ops.append({"op": "delete", "store": "modules", "id": ref, "data": None})
        ops.append({"op": "delete", "store": "entitlements", "id": f"ent-{ref}", "data": None})
    return await batch(d.admin, ops)


async def counts(d: Desk) -> tuple[int, int]:
    async with d.database.sessions() as session:
        lists = (await session.execute(select(func.count()).select_from(ProjectChecklist))).scalar_one()
        steps = (await session.execute(select(func.count()).select_from(ChecklistStep))).scalar_one()
        return lists, steps


async def test_no_checklist_reopen_works(desk: Desk) -> None:  # noqa: F811
    ref = await desk.module("server")
    await confirm(desk, ref)
    assert (await reopen(desk, ref)).status_code == 204
    project = await stored_project(desk)
    assert project["classify"] is None and project["intake"]
    assert (await desk.admin.get(f"/store/modules/{ref}")).status_code == 404
    assert (await reopen(desk, only="intake")).status_code == 204
    assert (await stored_project(desk))["intake"] is None


async def test_draft_only_is_discarded_with_the_reopen(desk: Desk) -> None:  # noqa: F811
    ref = await desk.module("server")
    await desk.draft(ref)
    await desk.draft()  # a whole-project draft too
    await confirm(desk, ref)
    assert await counts(desk) == (2, 6)
    assert (await reopen(desk, ref)).status_code == 204
    assert await counts(desk) == (0, 0)
    assert (await stored_project(desk))["classify"] is None
    async with desk.database.sessions() as session:
        found = await session.execute(select(AuditLog.reason).where(AuditLog.action == "checklist_discarded"))
        assert list(found.scalars()) == ["The review was reopened."] * 2


async def test_published_checklist_locks_the_reopen_and_nothing_changes(desk: Desk) -> None:  # noqa: F811
    ref = await desk.module("server")
    await desk.published(ref)
    await desk.draft()  # a draft beside it must survive the refused reopen as well
    await confirm(desk, ref)
    before = await stored_project(desk)
    response = await reopen(desk, ref)
    assert response.status_code == 409 and response.json()["code"] == "classification_locked"
    assert "locked because a checklist was published" in response.json()["message"]
    assert await counts(desk) == (2, 6)
    assert await stored_project(desk) == before
    assert (await desk.admin.get(f"/store/modules/{ref}")).status_code == 200
    again = await reopen(desk, ref, only="intake")
    assert again.status_code == 409 and again.json()["code"] == "classification_locked"
    assert [s["state"] for s in await desk.steps(desk.eng, None) if s["module_ref"] == ref] == ["pending"] * 3


async def test_an_empty_or_finished_published_checklist_also_locks(desk: Desk) -> None:  # noqa: F811
    ref = await desk.module("server")
    made = await desk.published(ref)
    for step in await desk.steps(desk.admin, made):
        assert (
            await desk.eng.post(f"/projects/{desk.project}/checklist/steps/{step['id']}/skip", json={"reason": "n/a"})
        ).status_code in (200, 204, 400, 409)
    await confirm(desk, ref)
    assert (await reopen(desk, ref)).status_code == 409


async def test_deleting_a_module_with_a_published_checklist_is_refused(desk: Desk) -> None:  # noqa: F811
    ref, other = await desk.module("server"), await desk.module("firewall")
    await desk.published(ref)
    response = await batch(desk.admin, [{"op": "delete", "store": "modules", "id": ref, "data": None}])
    assert response.status_code == 409 and response.json()["code"] == "classification_locked"
    assert (
        await batch(desk.admin, [{"op": "delete", "store": "modules", "id": other, "data": None}])
    ).status_code == 204
    assert await counts(desk) == (1, 3)


async def test_the_rules_cannot_reclassify_lines_while_a_checklist_is_published(desk: Desk) -> None:  # noqa: F811
    await desk.published()  # a whole-project checklist; the classification is not confirmed
    line = {
        "id": str(uuid.uuid4()),
        "projectId": desk.project,
        "kind": "unknown",
        "moduleType": None,
        "pairedToLineId": None,
    }
    assert (
        await batch(desk.admin, [{"op": "put", "store": "lines", "id": line["id"], "data": line}])
    ).status_code == 204
    by_rules = {**line, "kind": "product", "moduleType": "server", "classificationSource": "rule"}
    refused = await batch(desk.admin, [{"op": "put", "store": "lines", "id": line["id"], "data": by_rules}])
    assert refused.status_code == 409 and refused.json()["code"] == "classification_locked"
    by_hand = {**by_rules, "classificationSource": "manual"}
    assert (
        await batch(desk.admin, [{"op": "put", "store": "lines", "id": line["id"], "data": by_hand}])
    ).status_code == 204


async def test_a_project_not_in_progress_keeps_today_behaviour(desk: Desk) -> None:  # noqa: F811
    ref = await desk.module("server")
    await desk.published(ref)
    await confirm(desk, ref)
    await set_status(desk.database, desk.project, "on_hold")
    response = await reopen(desk, ref)
    assert response.status_code == 409 and response.json()["code"] == "project_locked"


async def test_the_hyper_v_choice_still_works_after_a_reopen_with_no_checklist(office: Office) -> None:  # noqa: F811
    await seed_all_versions(office.database)
    project = (await office.admin.get(f"/store/projects/{office.project}")).json()
    confirmed = {**project, "intake": CONFIRMED, "classify": CONFIRMED}
    assert (
        await batch(office.admin, [{"op": "put", "store": "projects", "id": office.project, "data": confirmed}])
    ).status_code == 204
    reopened = {**confirmed, "classify": None}
    assert (
        await batch(office.admin, [{"op": "put", "store": "projects", "id": office.project, "data": reopened}])
    ).status_code == 204
    made = await generate(office, {"hyper_v": True})
    assert made.status_code == 201 and made.json()["steps"] == 41, made.text
    assert (await office.admin.get(f"/projects/{office.project}/checklists")).json()[0]["options"] == {"hyper_v": True}

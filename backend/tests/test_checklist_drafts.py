"""A checklist per module, a draft until the Admin publishes it (ADR 0008): generating, who sees what, publishing and
its alerts, discarding, the rules that protect a published checklist, order inside one checklist, and the migration."""

import uuid
from typing import Any

import httpx
import pytest
from sqlalchemy import func, select, text, update
from sqlalchemy.ext.asyncio import create_async_engine

from app.db import Database
from app.errors import AppError
from app.models import (
    AuditLog,
    ChecklistEvidence,
    ChecklistStep,
    Notification,
    Project,
    ProjectChecklist,
    ProjectRecord,
    StoredFile,
    User,
)
from app.schemas.common import StepIn, StepPatch
from app.services import checklist
from tests.conftest import Clients, migrate, scratch_database
from tests.test_accounts_and_access import create_project, make_user, signed_in
from tests.test_checklist import PNG, b64
from tests.test_sop import published_set, user_of

WORK = {"work_type": "new"}


class Desk:
    """An Admin, an engineer assigned to the project, one who is not, a project and a published general SOP."""

    def __init__(self, database: Database, admin: httpx.AsyncClient, eng: httpx.AsyncClient, other: httpx.AsyncClient):
        self.database, self.admin, self.eng, self.other = database, admin, eng, other
        self.project = ""
        self.eng_id = ""

    def cl(self, tail: str = "") -> str:
        return f"/projects/{self.project}/checklists{tail}"

    async def module(self, module_type: str = "server") -> str:
        """A module record, written where the frontend's data layer writes it (the record store). A firewall also
        gets its product line, which names the brand its checklist is chosen by."""
        ref = str(uuid.uuid4())
        async with self.database.sessions() as session, session.begin():
            data: dict[str, Any] = {"id": ref, "projectId": self.project, "moduleType": module_type}
            if module_type == "firewall":
                line = str(uuid.uuid4())
                line_data = {"id": line, "title": "FortiGate FG-TEST appliance", "moduleType": module_type}
                session.add(ProjectRecord(store="lines", id=line, project_id=uuid.UUID(self.project), data=line_data))
                data["productLineId"] = line
            session.add(ProjectRecord(store="modules", id=ref, project_id=uuid.UUID(self.project), data=data))
        return ref

    async def generate(self, module_ref: str | None = None, **extra: Any) -> httpx.Response:
        body: dict[str, Any] = {**WORK, **extra}
        if module_ref:
            body["module_ref"] = module_ref
        return await self.admin.post(self.cl(), json=body)

    async def draft(self, module_ref: str | None = None) -> str:
        made = await self.generate(module_ref)
        assert made.status_code == 201, made.text
        return str(made.json()["id"])

    async def published(self, module_ref: str | None = None) -> str:
        made = await self.draft(module_ref)
        assert (await self.admin.post(self.cl(f"/{made}/publish"))).status_code == 204
        return made

    async def steps(self, client: httpx.AsyncClient, checklist_id: str | None = None) -> list[dict[str, Any]]:
        response = await client.get(f"/projects/{self.project}/checklist")
        assert response.status_code == 200, response.text
        steps: list[dict[str, Any]] = response.json()["steps"]
        return [s for s in steps if checklist_id in (None, s["checklist_id"])]

    async def alerts(self, email: str, make_client: Clients) -> list[dict[str, Any]]:
        client = await signed_in(make_client, email)
        items: list[dict[str, Any]] = (await client.get("/notifications")).json()["items"]
        return [n for n in items if n["type"] == "checklist_published"]


@pytest.fixture
async def desk(make_client: Clients, database: Database) -> Desk:
    await make_user(database, "admin@test.com", "admin")
    await make_user(database, "eng@test.com", "engineer", name="Eng One")
    await make_user(database, "other@test.com", "engineer", name="Eng Two")
    admin = await signed_in(make_client, "admin@test.com")
    d = Desk(
        database, admin, await signed_in(make_client, "eng@test.com"), await signed_in(make_client, "other@test.com")
    )
    d.project = await create_project(admin, "PRJ-2026-0001", "Acme Ltd")
    users = (await admin.get("/users")).json()
    d.eng_id = next(u["id"] for u in users if u["email"] == "eng@test.com")
    assert (await admin.put(f"/projects/{d.project}/assignments", json={"engineer_ids": [d.eng_id]})).status_code == 200
    admin_user = await user_of(database, "admin@test.com")
    await published_set(database, admin_user, "general")
    await published_set(database, admin_user, "fortigate", module_type="firewall-fortigate")
    return d


async def set_status(database: Database, project: str, status: str) -> None:
    async with database.sessions() as session, session.begin():
        await session.execute(update(Project).where(Project.id == uuid.UUID(project)).values(status=status))


# generating


async def test_generate_makes_a_draft_with_copied_steps(desk: Desk) -> None:
    ref = await desk.module("server")
    made = await desk.generate(ref)
    assert made.status_code == 201 and made.json()["status"] == "draft" and made.json()["steps"] == 3
    steps = await desk.steps(desk.admin)
    assert [(s["title"], s["state"], s["checklist_status"]) for s in steps] == [
        ("One", "pending", "draft"),
        ("Two", "pending", "draft"),
        ("Three", "pending", "draft"),
    ]
    assert {(s["module_ref"], s["module_type"]) for s in steps} == {(ref, "server")}
    assert all(s["sop_step_id"] and s["sop_version_id"] and s["checklist_id"] == made.json()["id"] for s in steps)
    async with desk.database.sessions() as session:
        entry = (await session.execute(select(AuditLog).where(AuditLog.action == "checklist_generated"))).scalar_one()
        assert (entry.details or {})["moduleRef"] == ref and (entry.details or {})["checklistId"] == made.json()["id"]


async def test_a_second_generate_for_the_same_module_is_refused_and_another_module_works(desk: Desk) -> None:
    first, second = await desk.module("server"), await desk.module("firewall")
    assert (await desk.generate(first)).status_code == 201
    again = await desk.generate(first)
    assert again.status_code == 409 and again.json()["code"] == "checklist_exists"
    assert (await desk.generate(second)).status_code == 201
    assert (await desk.generate()).status_code == 201  # the whole project has its own checklist
    whole_again = await desk.generate()
    assert whole_again.status_code == 409 and whole_again.json()["code"] == "checklist_exists"
    async with desk.database.sessions() as session:
        assert (await session.execute(select(func.count()).select_from(ProjectChecklist))).scalar_one() == 3
        assert (await session.execute(select(func.count()).select_from(ChecklistStep))).scalar_one() == 9


async def test_generate_checks_the_module_and_the_work_type(desk: Desk) -> None:
    other_project = await create_project(desk.admin, "PRJ-2026-0002", "Beta Ltd")
    async with desk.database.sessions() as session, session.begin():
        foreign = str(uuid.uuid4())
        data = {"id": foreign, "projectId": other_project, "moduleType": "server"}
        session.add(ProjectRecord(store="modules", id=foreign, project_id=uuid.UUID(other_project), data=data))
    assert (await desk.generate(str(uuid.uuid4()))).status_code == 404  # no such module
    assert (await desk.generate(foreign)).status_code == 404  # a module of another project
    ref = await desk.module("server")
    wrong = await desk.generate(ref, module_type="firewall")
    assert wrong.status_code == 400 and wrong.json()["code"] == "module_type_mismatch"
    assert (await desk.admin.post(desk.cl(), json={"work_type": "later"})).status_code == 422
    assert (await desk.generate(ref, module_type="server")).status_code == 201


# who sees a draft


async def test_an_engineer_cannot_see_or_act_on_a_draft(desk: Desk) -> None:
    draft = await desk.draft(await desk.module())
    step = (await desk.steps(desk.admin))[0]["id"]
    assert await desk.steps(desk.eng) == []
    assert (await desk.eng.get(desk.cl())).json() == []
    assert [c["id"] for c in (await desk.admin.get(desk.cl())).json()] == [draft]
    base = f"/projects/{desk.project}/checklist/steps/{step}"
    for call in (
        desk.eng.post(f"{base}/complete"),
        desk.eng.post(f"{base}/untick"),
        desk.eng.post(f"{base}/evidence", json={"name": "p.png", "content": b64(PNG)}),
        desk.eng.post(f"{base}/comments", json={"body": "hello"}),
    ):
        assert (await call).status_code == 404
    work = (await desk.eng.get(f"/projects/{desk.project}/work")).json()
    assert work["steps"] == []
    mine = (await desk.eng.get("/my/projects")).json()
    assert [(p["step_count"], p["steps_done"]) for p in mine] == [(0, 0)]
    async with desk.database.sessions() as session:
        assert (await session.execute(select(ChecklistStep.state))).scalars().all() == ["pending"] * 3


# publishing


async def test_publish_shows_the_checklist_and_alerts_only_the_assigned_engineers(
    desk: Desk, make_client: Clients
) -> None:
    removed = await make_user(desk.database, "gone@test.com", "engineer")
    assert (
        await desk.admin.put(
            f"/projects/{desk.project}/assignments", json={"engineer_ids": [desk.eng_id, str(removed)]}
        )
    ).status_code == 200
    assert (await desk.admin.delete(f"/projects/{desk.project}/assignments/{removed}")).status_code == 204
    ref = await desk.module("firewall")
    draft = await desk.draft(ref)
    assert await desk.alerts("eng@test.com", make_client) == []
    assert (await desk.admin.post(desk.cl(f"/{draft}/publish"))).status_code == 204

    visible = await desk.steps(desk.eng)
    assert [s["title"] for s in visible] == ["One", "Two", "Three"]
    assert {s["checklist_status"] for s in visible} == {"published"}
    assert [(c["status"], c["step_count"]) for c in (await desk.eng.get(desk.cl())).json()] == [("published", 3)]
    alerts = await desk.alerts("eng@test.com", make_client)
    assert [(a["title"], a["message"], a["project_id"]) for a in alerts] == [
        ("Checklist ready", "Checklist for Firewall is ready", desk.project)
    ]
    assert await desk.alerts("other@test.com", make_client) == []  # not on the project
    assert await desk.alerts("gone@test.com", make_client) == []  # removed from it
    assert await desk.alerts("admin@test.com", make_client) == []
    async with desk.database.sessions() as session:
        row = (await session.execute(select(ProjectChecklist))).scalar_one()
        assert row.status == "published" and row.published_at is not None and row.published_by is not None
        entry = (await session.execute(select(AuditLog).where(AuditLog.action == "checklist_published"))).scalar_one()
        assert (entry.details or {})["alerted"] == 1
    assert (
        await desk.eng.post(f"/projects/{desk.project}/checklist/steps/{visible[0]['id']}/complete")
    ).status_code == 204


async def test_publishing_an_empty_or_a_published_checklist_is_refused(desk: Desk) -> None:
    ref = await desk.module()
    draft = await desk.draft(ref)
    for step in [s["id"] for s in await desk.steps(desk.admin)]:
        assert (await desk.admin.delete(f"/projects/{desk.project}/checklist/steps/{step}")).status_code == 204
    empty = await desk.admin.post(desk.cl(f"/{draft}/publish"))
    assert empty.status_code == 409 and empty.json()["code"] == "checklist_empty"
    added = await desk.admin.post(desk.cl(f"/{draft}/steps"), json={"phase": "installation", "title": "Only step"})
    assert added.status_code == 201
    assert (await desk.admin.post(desk.cl(f"/{draft}/publish"))).status_code == 204
    again = await desk.admin.post(desk.cl(f"/{draft}/publish"))
    assert again.status_code == 409 and again.json()["code"] == "checklist_published"
    assert (await desk.admin.post(desk.cl(f"/{uuid.uuid4()}/publish"))).status_code == 404


# discarding


async def test_a_draft_can_be_discarded_and_a_published_checklist_cannot(desk: Desk) -> None:
    ref = await desk.module()
    draft = await desk.draft(ref)
    assert (await desk.admin.delete(desk.cl(f"/{draft}"))).status_code == 204
    assert await desk.steps(desk.admin) == [] and (await desk.admin.get(desk.cl())).json() == []
    async with desk.database.sessions() as session:
        assert (await session.execute(select(func.count()).select_from(ChecklistStep))).scalar_one() == 0
        assert (await session.execute(select(AuditLog).where(AuditLog.action == "checklist_discarded"))).scalar_one()
    assert (await desk.admin.delete(desk.cl(f"/{draft}"))).status_code == 404
    again = await desk.draft(ref)  # the module can be drafted again
    assert (await desk.admin.post(desk.cl(f"/{again}/publish"))).status_code == 204
    refused = await desk.admin.delete(desk.cl(f"/{again}"))
    assert refused.status_code == 409 and refused.json()["code"] == "checklist_published"
    assert len(await desk.steps(desk.admin)) == 3


# order inside one checklist


async def test_step_order_does_not_cross_modules(desk: Desk) -> None:
    first = await desk.published(await desk.module("server"))
    second = await desk.published(await desk.module("firewall"))
    steps = await desk.steps(desk.eng)
    shown = [(s["checklist_id"], s["locked"]) for s in steps]
    assert shown == [(first, False), (first, True), (first, True), (second, False), (second, True), (second, True)]
    second_first = steps[3]["id"]
    base = f"/projects/{desk.project}/checklist/steps"
    # the second module's first step is open while the first module has done nothing
    assert (await desk.eng.post(f"{base}/{second_first}/complete")).status_code == 204
    assert (
        await desk.eng.post(f"{base}/{second_first}/evidence", json={"name": "p.png", "content": b64(PNG)})
    ).status_code == 204
    assert (await desk.eng.post(f"{base}/{second_first}/complete")).status_code == 204
    after = await desk.steps(desk.eng)
    assert [s["locked"] for s in after if s["checklist_id"] == second] == [False, False, True]
    assert [s["locked"] for s in after if s["checklist_id"] == first] == [False, True, True]  # unchanged
    blocked = await desk.eng.post(f"{base}/{steps[1]['id']}/complete")  # inside a checklist the order still holds
    assert blocked.status_code == 409 and blocked.json()["code"] == "step_locked"


# the migration


async def test_the_migration_keeps_existing_steps_in_one_published_checklist(admin_url: str) -> None:
    project_a, project_b, empty = (str(uuid.uuid4()) for _ in range(3))
    customer = str(uuid.uuid4())
    async with scratch_database(admin_url, None) as url:
        await migrate(url, "0006")
        engine = create_async_engine(url)
        async with engine.begin() as conn:
            await conn.execute(
                text(
                    "INSERT INTO customers (id, number, name, created_at, data) "
                    "VALUES (:id, 'CUS-1', 'Acme', now(), '{}'::jsonb)"
                ),
                {"id": customer},
            )
            for pid, number in ((project_a, "PRJ-1"), (project_b, "PRJ-2"), (empty, "PRJ-3")):
                await conn.execute(
                    text(
                        "INSERT INTO projects (id, number, customer_id, status, created_at, data) "
                        "VALUES (:id, :n, :c, 'in_progress', now(), '{}'::jsonb)"
                    ),
                    {"id": pid, "n": number, "c": customer},
                )
            for pid, count in ((project_a, 3), (project_b, 1)):
                for i in range(count):
                    await conn.execute(
                        text(
                            "INSERT INTO checklist_steps (id, project_id, phase, position, title, state, done) "
                            "VALUES (gen_random_uuid(), :p, 'installation', :i, :t, 'complete', true)"
                        ),
                        {"p": pid, "i": i + 1, "t": f"Step {i + 1}"},
                    )
        await engine.dispose()

        await migrate(url)
        engine = create_async_engine(url)
        async with engine.connect() as conn:
            rows = (
                await conn.execute(
                    text(
                        "SELECT c.project_id::text, c.status, c.module_ref, c.work_type, count(s.id), "
                        "bool_and(s.state = 'complete') "
                        "FROM project_checklists c JOIN checklist_steps s ON s.checklist_id = c.id "
                        "GROUP BY c.id, c.project_id, c.status, c.module_ref, c.work_type ORDER BY 5 DESC"
                    )
                )
            ).all()
            orphans = (
                await conn.execute(text("SELECT count(*) FROM checklist_steps WHERE checklist_id IS NULL"))
            ).scalar_one()
            total = (await conn.execute(text("SELECT count(*) FROM project_checklists"))).scalar_one()
        assert [tuple(r) for r in rows] == [
            (project_a, "published", None, "new", 3, True),
            (project_b, "published", None, "new", 1, True),
        ]
        assert orphans == 0 and total == 2  # a project with no steps gets no checklist
        await engine.dispose()

        await migrate(url, "0006", down=True)  # and it goes back without losing the steps
        engine = create_async_engine(url)
        async with engine.connect() as conn:
            assert (await conn.execute(text("SELECT count(*) FROM checklist_steps"))).scalar_one() == 4
        await engine.dispose()


async def test_a_migrated_project_is_still_visible_to_its_engineer(desk: Desk) -> None:
    """A whole-project published checklist, as the migration makes, shows its steps to the engineer."""
    kept = await desk.published()
    assert [s["checklist_id"] for s in await desk.steps(desk.eng)] == [kept] * 3
    assert (await desk.eng.get(f"/projects/{desk.project}/work")).json()["steps"][0]["module_ref"] is None
    mine = (await desk.eng.get("/my/projects")).json()
    assert [(p["step_count"], p["steps_done"]) for p in mine] == [(3, 0)]


# locked projects


@pytest.mark.parametrize("status", ["on_hold", "cancelled", "closed"])
async def test_a_project_that_is_not_in_progress_refuses_generate_publish_and_discard(desk: Desk, status: str) -> None:
    ref, spare = await desk.module("server"), await desk.module("nas")
    draft = await desk.draft(ref)
    await set_status(desk.database, desk.project, status)
    refusals = [
        await desk.generate(spare),
        await desk.admin.post(desk.cl(f"/{draft}/publish")),
        await desk.admin.delete(desk.cl(f"/{draft}")),
        await desk.admin.post(desk.cl(f"/{draft}/steps"), json={"phase": "installation", "title": "Late"}),
    ]
    for response in refusals:
        assert response.status_code == 409 and response.json()["code"] == "project_locked"
    assert len(await desk.steps(desk.admin)) == 3  # reading still works, and nothing changed
    async with desk.database.sessions() as session:
        assert (await session.execute(select(ProjectChecklist.status))).scalars().all() == ["draft"]


# who may do what


async def test_only_an_admin_can_generate_publish_discard_or_edit_a_checklist(desk: Desk) -> None:
    ref = await desk.module()
    draft = await desk.draft(ref)
    step = (await desk.steps(desk.admin))[0]["id"]
    ids = [s["id"] for s in await desk.steps(desk.admin)]
    for client in (desk.eng, desk.other):
        for response in (
            await client.post(desk.cl(), json={**WORK, "module_ref": ref}),
            await client.post(desk.cl(f"/{draft}/publish")),
            await client.delete(desk.cl(f"/{draft}")),
            await client.post(desk.cl(f"/{draft}/steps"), json={"phase": "installation", "title": "x"}),
            await client.put(desk.cl(f"/{draft}/order"), json={"step_ids": ids}),
            await client.patch(f"/projects/{desk.project}/checklist/steps/{step}", json={"title": "x"}),
        ):
            assert response.status_code in (403, 404)
    assert (await desk.other.get(desk.cl())).status_code == 404  # not assigned to this project at all
    async with desk.database.sessions() as session:
        assert (await session.execute(select(ProjectChecklist.status))).scalars().all() == ["draft"]
        assert (await session.execute(select(func.count()).select_from(ChecklistStep))).scalar_one() == 3


# editing a draft, and a published checklist


async def test_the_admin_edits_a_draft_freely(desk: Desk) -> None:
    draft = await desk.draft(await desk.module())
    steps = await desk.steps(desk.admin)
    one, two, three = (s["id"] for s in steps)
    base = f"/projects/{desk.project}/checklist/steps"
    assert (await desk.admin.patch(f"{base}/{one}", json={"title": "Rack it"})).status_code == 204
    assert (await desk.admin.delete(f"{base}/{two}")).status_code == 204
    added = await desk.admin.post(desk.cl(f"/{draft}/steps"), json={"phase": "configuration", "title": "Extra"})
    assert added.status_code == 201
    order = [three, one, added.json()["id"]]
    assert (await desk.admin.put(desk.cl(f"/{draft}/order"), json={"step_ids": order})).status_code == 204
    after = await desk.steps(desk.admin)
    assert [(s["phase"], s["title"]) for s in after] == [
        ("installation", "Three"),
        ("installation", "Rack it"),
        ("configuration", "Extra"),
    ]
    short = await desk.admin.put(desk.cl(f"/{draft}/order"), json={"step_ids": order[:2]})
    assert short.status_code == 400 and short.json()["code"] == "invalid_order"
    elsewhere = await desk.published(await desk.module("nas"))  # a step list of another checklist is not accepted
    assert (await desk.admin.put(desk.cl(f"/{elsewhere}/order"), json={"step_ids": order})).status_code == 400


async def test_after_publishing_steps_can_be_added_and_renamed(desk: Desk) -> None:
    done = await desk.published(await desk.module())
    steps = await desk.steps(desk.eng)
    first = steps[0]["id"]
    base = f"/projects/{desk.project}/checklist/steps"
    assert (await desk.eng.post(f"{base}/{first}/complete")).status_code == 204  # now awaiting evidence
    added = await desk.admin.post(desk.cl(f"/{done}/steps"), json={"phase": "configuration", "title": "Added later"})
    assert added.status_code == 201
    assert (await desk.admin.patch(f"{base}/{first}", json={"title": "Renamed after start"})).status_code == 204
    titles = [s["title"] for s in await desk.steps(desk.eng)]
    assert titles == ["Renamed after start", "Two", "Three", "Added later"]


async def test_after_publishing_only_untouched_steps_can_be_deleted_or_moved(desk: Desk) -> None:
    done = await desk.published(await desk.module())
    one, two, three = (s["id"] for s in await desk.steps(desk.eng))
    base = f"/projects/{desk.project}/checklist/steps"
    started = await desk.eng.post(f"{base}/{one}/complete")  # step one awaits evidence
    assert started.status_code == 204

    def refused(response: httpx.Response) -> None:
        assert response.status_code == 409 and response.json()["code"] == "step_in_use", response.text
        assert response.json()["message"] and response.json()["reason"]

    refused(await desk.admin.delete(f"{base}/{one}"))  # started
    refused(await desk.admin.patch(f"{base}/{one}", json={"phase": "configuration"}))  # moving it to another phase
    refused(await desk.admin.put(desk.cl(f"/{done}/order"), json={"step_ids": [two, one, three]}))  # moves step one
    assert (
        await desk.eng.post(f"{base}/{one}/evidence", json={"name": "p.png", "content": b64(PNG)})
    ).status_code == 204
    refused(await desk.admin.delete(f"{base}/{one}"))  # with evidence
    assert (await desk.eng.post(f"{base}/{one}/complete")).status_code == 204
    refused(await desk.admin.delete(f"{base}/{one}"))  # complete

    # a comment alone also protects a step that is still pending
    assert (await desk.eng.post(f"{base}/{two}/comments", json={"body": "Seen on site"})).status_code == 204
    refused(await desk.admin.delete(f"{base}/{two}"))
    refused(await desk.admin.put(desk.cl(f"/{done}/order"), json={"step_ids": [one, three, two]}))

    # a pending step with no evidence and no comments can still go, and steps can swap among themselves
    extra = await desk.admin.post(desk.cl(f"/{done}/steps"), json={"phase": "installation", "title": "Spare"})
    extra_id = extra.json()["id"]
    assert (
        await desk.admin.put(desk.cl(f"/{done}/order"), json={"step_ids": [one, two, extra_id, three]})
    ).status_code == 204
    assert (
        await desk.admin.put(desk.cl(f"/{done}/order"), json={"step_ids": [one, two, three, extra_id]})
    ).status_code == 204
    assert (await desk.admin.delete(f"{base}/{extra_id}")).status_code == 204
    assert (await desk.admin.delete(f"{base}/{three}")).status_code == 204
    remaining = [s["title"] for s in await desk.steps(desk.eng)]
    assert remaining == ["One", "Two"]


async def test_reset_works_only_on_an_unfinished_step_of_a_published_checklist(desk: Desk) -> None:
    draft = await desk.draft(await desk.module("server"))
    step = (await desk.steps(desk.admin, draft))[0]["id"]
    refused = await desk.admin.post(f"/projects/{desk.project}/checklist/steps/{step}/reset")
    assert refused.status_code == 409 and refused.json()["code"] == "checklist_draft"
    assert refused.json()["message"] == "A draft checklist has nothing to reset."
    assert (await desk.admin.post(desk.cl(f"/{draft}/publish"))).status_code == 204

    base = f"/projects/{desk.project}/checklist/steps/{step}"
    assert (await desk.eng.post(f"{base}/complete")).status_code == 204
    file = {"name": "p.png", "content": b64(PNG)}
    assert (await desk.eng.post(f"{base}/evidence", json=file)).status_code == 204
    assert (await desk.admin.post(f"{base}/reset")).status_code == 204  # reopened, evidence cleared
    reopened = (await desk.steps(desk.eng, draft))[0]
    assert reopened["state"] == "pending" and reopened["evidence"] == []
    assert (await desk.eng.post(f"{base}/complete")).status_code == 204  # the engineer starts it again
    assert (await desk.eng.post(f"{base}/evidence", json=file)).status_code == 204
    assert (await desk.eng.post(f"{base}/complete")).status_code == 204

    # finished: its evidence is up for review, so it is never wiped
    finished = await desk.admin.post(f"{base}/reset")
    assert finished.status_code == 409 and finished.json()["code"] == "step_finished"
    assert (await desk.admin.post(f"{base}/approve", json={"attempt": 1})).status_code == 204
    assert (await desk.admin.post(f"{base}/reset")).status_code == 409
    kept = (await desk.steps(desk.eng, draft))[0]
    assert kept["state"] == "complete" and len(kept["evidence"]) == 1


async def test_every_admin_write_rereads_the_project_under_a_lock(desk: Desk) -> None:
    """The project object the route loaded can be out of date. Each write must look at the current status, so a project
    put on hold a moment earlier is refused even though the stale object still says in progress."""
    draft = await desk.draft(await desk.module("server"))
    spare = await desk.module("nas")
    step_ids = [uuid.UUID(s["id"]) for s in await desk.steps(desk.admin, draft)]
    admin = await user_of(desk.database, "admin@test.com")
    project_id = uuid.UUID(desk.project)
    calls: dict[str, Any] = {
        "publish": lambda s, p: checklist.publish_checklist(s, admin, p, uuid.UUID(draft)),
        "discard": lambda s, p: checklist.discard_checklist(s, admin, p, uuid.UUID(draft)),
        "add": lambda s, p: checklist.create_step(
            s, admin, p, uuid.UUID(draft), StepIn(phase="installation", title="Late")
        ),
        "edit": lambda s, p: checklist.update_step(s, admin, p, step_ids[0], StepPatch(title="Renamed")),
        "delete": lambda s, p: checklist.delete_step(s, admin, p, step_ids[0]),
        "reorder": lambda s, p: checklist.reorder(s, admin, p, uuid.UUID(draft), list(reversed(step_ids))),
        "reset": lambda s, p: checklist.reset_step(s, admin, p, step_ids[0]),
        "generate": lambda s, p: checklist.generate_checklist(s, admin, p, spare, None, "new"),
    }
    for name, call in calls.items():
        await set_status(desk.database, desk.project, "in_progress")
        with pytest.raises(AppError) as refused:
            async with desk.database.sessions() as session, session.begin():
                stale = await session.get(Project, project_id)
                assert stale is not None and stale.status == "in_progress"
                await set_status(desk.database, desk.project, "on_hold")  # changed after the project was read
                await call(session, stale)
        assert refused.value.code == "project_locked", name
        assert refused.value.status == 409, name
    async with desk.database.sessions() as session:
        assert (await session.execute(select(func.count()).select_from(ChecklistStep))).scalar_one() == 3
        assert (await session.execute(select(ProjectChecklist.status))).scalars().all() == ["draft"]


async def test_publish_alerts_only_active_engineers_assigned_to_this_project(desk: Desk, make_client: Clients) -> None:
    inactive = await make_user(desk.database, "inactive@test.com", "engineer")
    elsewhere = await make_user(desk.database, "elsewhere@test.com", "engineer")
    assert (
        await desk.admin.put(
            f"/projects/{desk.project}/assignments", json={"engineer_ids": [desk.eng_id, str(inactive)]}
        )
    ).status_code == 200
    second = await create_project(desk.admin, "PRJ-2026-0002", "Beta Ltd")
    assert (
        await desk.admin.put(f"/projects/{second}/assignments", json={"engineer_ids": [str(elsewhere)]})
    ).status_code == 200
    async with desk.database.sessions() as session, session.begin():  # deactivated after being assigned
        await session.execute(update(User).where(User.id == inactive).values(is_active=False))

    await desk.published(await desk.module("server"))
    assert len(await desk.alerts("eng@test.com", make_client)) == 1
    async with desk.database.sessions() as session:
        recipients = (
            (
                await session.execute(
                    select(User.email)
                    .join(Notification, Notification.user_id == User.id)
                    .where(Notification.type == "checklist_published")
                )
            )
            .scalars()
            .all()
        )
    assert recipients == ["eng@test.com"]  # not the deactivated one, not the other project's, not the Admin


async def test_an_engineer_can_open_evidence_of_a_published_checklist_only(desk: Desk) -> None:
    """Evidence cannot be added to a draft through the API, so this one is put there directly."""
    draft = await desk.draft(await desk.module("server"))
    step = uuid.UUID((await desk.steps(desk.admin, draft))[0]["id"])
    admin = await user_of(desk.database, "admin@test.com")
    file_id, evidence_id = uuid.uuid4(), uuid.uuid4()
    async with desk.database.sessions() as session, session.begin():
        session.add(
            StoredFile(
                id=file_id,
                project_id=uuid.UUID(desk.project),
                name="x.png",
                media_type="image/png",
                size=len(PNG),
                sha256="0" * 64,
                content=PNG,
            )
        )
        await session.flush()
        session.add(
            ChecklistEvidence(
                id=evidence_id, step_id=step, project_id=uuid.UUID(desk.project), file_id=file_id, uploaded_by=admin.id
            )
        )
    for tail in ("content", "view"):
        url = f"/projects/{desk.project}/checklist/evidence/{evidence_id}/{tail}"
        assert (await desk.eng.get(url)).status_code == 404  # a draft's evidence
        assert (await desk.other.get(url)).status_code == 404
        opened = await desk.admin.get(url)
        assert opened.status_code == 200 and opened.content == PNG
    assert (await desk.admin.post(desk.cl(f"/{draft}/publish"))).status_code == 204
    # once published an engineer reads it in the page; downloading stays with the Admin
    for tail, status in (("content", 403), ("view", 200)):
        url = f"/projects/{desk.project}/checklist/evidence/{evidence_id}/{tail}"
        assert (await desk.eng.get(url)).status_code == status


# the order and the names the engineer's cards share with the Admin's page


async def saved_modules(desk: Desk, modules: list[tuple[str, str, int]]) -> list[str]:
    """Saves an active PI, then one product line and module per (type, title, line number) through the record store, as
    the frontend does, all modules with one `createdAt`. Returns the module ids in the order they were saved."""
    document = str(uuid.uuid4())
    ops: list[dict[str, Any]] = [
        {"op": "put", "store": "documents", "id": document, "data": {"projectId": desk.project, "active": True}}
    ]
    refs = []
    for module_type, title, number in modules:
        line, ref = str(uuid.uuid4()), str(uuid.uuid4())
        line_data = {"projectId": desk.project, "documentId": document, "title": title, "no": number}
        module = {"projectId": desk.project, "moduleType": module_type, "productLineId": line, "createdAt": 1000}
        ops.append({"op": "put", "store": "lines", "id": line, "data": line_data})
        ops.append({"op": "put", "store": "modules", "id": ref, "data": module})
        refs.append(ref)
    saved = await desk.admin.post("/store/batch", json={"ops": ops})
    assert saved.status_code == 204, saved.text
    return refs


async def admin_order(desk: Desk) -> list[str]:
    """The module ids as the Admin's page gets them."""
    return [m["id"] for m in (await desk.admin.get("/store/modules")).json()]


async def cards_of(desk: Desk, client: httpx.AsyncClient) -> list[tuple[str, int, str | None]]:
    found = (await client.get(desk.cl())).json()
    return [(c["module_ref"], c["module_position"], c["line_title"]) for c in sorted(found, key=_position)]


def _position(summary: dict[str, Any]) -> int:
    return int(summary["module_position"])


async def test_engineers_get_the_admin_module_order_not_the_order_line_order(desk: Desk) -> None:
    # the NAS is order line 1, but the firewall was saved first, so the Admin's page shows the firewall first
    firewall, nas = await saved_modules(desk, [("firewall", "FortiGate FG-TEST", 2), ("nas", "Test NAS", 1)])
    await desk.published(nas)
    await desk.published(firewall)
    assert await admin_order(desk) == [firewall, nas]
    assert await cards_of(desk, desk.eng) == [(firewall, 0, None), (nas, 1, None)]

    # an update does not move a module
    module = (await desk.admin.get(f"/store/modules/{firewall}")).json()
    op = {"op": "put", "store": "modules", "id": firewall, "data": {**module, "status": "delivered"}}
    assert (await desk.admin.post("/store/batch", json={"ops": [op]})).status_code == 204
    assert await admin_order(desk) == [firewall, nas]
    assert await cards_of(desk, desk.eng) == [(firewall, 0, None), (nas, 1, None)]


async def test_two_modules_of_one_type_keep_the_admin_order_and_line_titles(desk: Desk) -> None:
    first, second = await saved_modules(desk, [("server", "File server", 1), ("server", "Backup server", 2)])
    await desk.published(second)  # generated in the opposite order
    await desk.published(first)
    expected = [(first, 0, "File server"), (second, 1, "Backup server")]
    assert await cards_of(desk, desk.eng) == expected
    assert await cards_of(desk, desk.admin) == expected


async def test_a_draft_twin_still_names_the_published_one_and_is_not_sent(desk: Desk) -> None:
    first, second = await saved_modules(desk, [("server", "File server", 1), ("server", "Backup server", 2)])
    await desk.draft(first)
    await desk.published(second)
    assert await cards_of(desk, desk.eng) == [(second, 1, "Backup server")]
    assert "File server" not in (await desk.eng.get(desk.cl())).text
    assert (await desk.other.get(desk.cl())).status_code == 404


async def test_migration_0014_numbers_existing_records_as_they_are_held(admin_url: str) -> None:
    async with scratch_database(admin_url, None) as url:
        await migrate(url, "0013")
        engine = create_async_engine(url)
        try:
            project, customer = uuid.uuid4(), uuid.uuid4()
            async with engine.begin() as conn:
                await conn.execute(
                    text(
                        "INSERT INTO customers (id, number, name, data, created_at) "
                        "VALUES (:id, 'C-1', 'Acme', '{}', now())"
                    ),
                    {"id": customer},
                )
                await conn.execute(
                    text(
                        "INSERT INTO projects (id, number, customer_id, status, data, created_at) "
                        "VALUES (:id, 'PRJ-2026-0001', :customer, 'in_progress', '{}', now())"
                    ),
                    {"id": project, "customer": customer},
                )
                for key in ("z-firewall", "a-nas"):
                    await conn.execute(
                        text(
                            "INSERT INTO project_records (store, id, project_id, data) "
                            "VALUES ('modules', :id, :project, '{}')"
                        ),
                        {"id": key, "project": project},
                    )
            await migrate(url, "0014")
            async with engine.connect() as conn:
                found = await conn.execute(text("SELECT id FROM project_records ORDER BY seq"))
                assert list(found.scalars()) == ["z-firewall", "a-nas"]
        finally:
            await engine.dispose()
        await migrate(url, "0013", down=True)
        await migrate(url, "head")

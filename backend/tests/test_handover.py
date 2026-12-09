"""Handing a half-finished project from one engineer to another.

The engineers here are temporary accounts made by each test; nothing depends on any real account or name."""

import uuid
from dataclasses import dataclass, field
from typing import Any

import httpx
import pytest
from sqlalchemy import select, update

from app.db import Database
from app.models import AuditLog, ChecklistStep, Project, ProjectAssignment, ProjectChecklist
from tests.conftest import Clients
from tests.test_accounts_and_access import create_project, make_user, signed_in
from tests.test_checklist import PNG, b64, published_checklist

STEPS = [
    ("installation", "Rack the server"),
    ("installation", "Cable the server"),
    ("installation", "Label the cables"),
    ("configuration", "Install the operating system"),
    ("configuration", "Harden the system"),
]


@dataclass
class Team:
    admin: httpx.AsyncClient
    first: httpx.AsyncClient
    second: httpx.AsyncClient
    third: httpx.AsyncClient
    ids: dict[str, str]
    project: str
    database: Database
    steps: list[str] = field(default_factory=list)
    checklist_id: str = ""

    def url(self, tail: str = "") -> str:
        return f"/projects/{self.project}/checklist{tail}"

    def checklist_url(self, tail: str = "") -> str:
        return f"/projects/{self.project}/checklists/{self.checklist_id}{tail}"

    def assignments(self, *names: str) -> dict[str, Any]:
        return {"engineer_ids": [self.ids[n] for n in names]}

    async def assign(self, *names: str) -> None:
        response = await self.admin.put(f"/projects/{self.project}/assignments", json=self.assignments(*names))
        assert response.status_code == 200, response.text

    async def finish(self, client: httpx.AsyncClient, index: int) -> None:
        assert (await client.post(self.url(f"/steps/{self.steps[index]}/complete"))).status_code == 204
        body = {"name": "photo.png", "content": b64(PNG)}
        assert (await client.post(self.url(f"/steps/{self.steps[index]}/evidence"), json=body)).status_code == 204
        assert (await client.post(self.url(f"/steps/{self.steps[index]}/complete"))).status_code == 204

    async def steps_of(self, client: httpx.AsyncClient) -> list[dict[str, Any]]:
        response = await client.get(self.url())
        assert response.status_code == 200, response.text
        steps: list[dict[str, Any]] = response.json()["steps"]
        return steps

    async def reassign(self, source: str = "first", target: str = "second") -> httpx.Response:
        return await self.admin.post(
            f"/projects/{self.project}/reassign", json={"from": self.ids[source], "to": self.ids[target]}
        )

    async def active(self) -> set[str]:
        rows = (await self.admin.get(f"/projects/{self.project}/assignments")).json()
        return {a["engineer_id"] for a in rows}

    async def set_status(self, status: str) -> None:
        async with self.database.sessions() as session, session.begin():
            await session.execute(update(Project).where(Project.id == uuid.UUID(self.project)).values(status=status))

    async def alerts(self, client: httpx.AsyncClient) -> list[str]:
        return [n["message"] for n in (await client.get("/notifications")).json()["items"]]


@pytest.fixture
async def team(make_client: Clients, database: Database) -> Team:
    await make_user(database, "boss@test.com", "admin", name="Boss")
    ids = {
        "first": str(await make_user(database, "one@test.com", "engineer", name="First Engineer")),
        "second": str(await make_user(database, "two@test.com", "engineer", name="Second Engineer")),
        "third": str(await make_user(database, "three@test.com", "engineer", name="Third Engineer")),
    }
    admin = await signed_in(make_client, "boss@test.com")
    project = await create_project(admin, "PRJ-2026-0042", "Acme Ltd")
    t = Team(
        admin,
        await signed_in(make_client, "one@test.com"),
        await signed_in(make_client, "two@test.com"),
        await signed_in(make_client, "three@test.com"),
        ids,
        project,
        database,
    )
    await t.assign("first")
    t.checklist_id = await published_checklist(database, project)
    for phase, title in STEPS:
        made = await admin.post(t.checklist_url("/steps"), json={"phase": phase, "title": title})
        assert made.status_code == 201, made.text
        t.steps.append(made.json()["id"])
    return t


# progress travels with the project


async def test_the_second_engineer_continues_where_the_first_stopped(team: Team) -> None:
    for i in range(3):
        await team.finish(team.first, i)
    comment = {"body": "Kept in mind"}
    assert (await team.first.post(team.url(f"/steps/{team.steps[3]}/comments"), json=comment)).status_code == 204
    before = await team.steps_of(team.admin)

    assert (await team.reassign()).status_code == 200

    after = await team.steps_of(team.second)
    assert [s["state"] for s in after] == ["complete"] * 3 + ["pending"] * 2
    # nothing about the finished work moved: same evidence, comments, who and when
    keys = ("evidence", "comments", "completed_by_id", "completed_at")
    assert [[s[k] for k in keys] for s in after] == [[s[k] for k in keys] for s in before]
    assert {s["completed_by_name"] for s in after[:3]} == {"First Engineer"}
    assert after[0]["completed_at"] is not None and after[3]["completed_by_name"] is None
    mine = (await team.second.get("/my/projects")).json()
    assert [(p["number"], p["steps_done"], p["step_count"], p["handed_over"]) for p in mine] == [
        ("PRJ-2026-0042", 3, 5, False)
    ]

    await team.finish(team.second, 3)
    done = await team.steps_of(team.admin)
    assert done[3]["state"] == "complete" and done[3]["completed_by_name"] == "Second Engineer"
    assert done[0]["completed_by_name"] == "First Engineer"  # the Admin sees the work of each engineer


async def test_a_reassignment_alerts_only_the_new_engineer_and_leaves_the_others(team: Team) -> None:
    await team.assign("first", "third")
    before_third = await team.alerts(team.third)
    before_first = await team.alerts(team.first)
    assert (await team.reassign()).status_code == 200
    assert (await team.alerts(team.second))[0] == "Project assigned to you: PRJ-2026-0042, Acme Ltd"
    assert await team.alerts(team.first) == before_first
    assert await team.alerts(team.third) == before_third
    assert await team.active() == {team.ids["second"], team.ids["third"]}  # the third engineer is untouched


async def test_the_history_is_kept_and_the_audit_log_says_who_from_whom_to_whom(team: Team) -> None:
    assert (await team.reassign()).status_code == 200
    async with team.database.sessions() as session:
        stmt = select(ProjectAssignment).where(ProjectAssignment.project_id == uuid.UUID(team.project))
        rows = (await session.execute(stmt.order_by(ProjectAssignment.assigned_at))).scalars().all()
        entry = (await session.execute(select(AuditLog).where(AuditLog.action == "project_handed_over"))).scalar_one()
    assert [
        (str(r.engineer_id), r.removed_at is not None, r.handed_over_to and str(r.handed_over_to)) for r in rows
    ] == [
        (team.ids["first"], True, team.ids["second"]),
        (team.ids["second"], False, None),
    ]
    assert rows[0].removed_by is not None and rows[0].removed_at == rows[1].assigned_at
    assert entry.details is not None
    assert entry.details["from"]["id"] == team.ids["first"] and entry.details["to"]["id"] == team.ids["second"]
    assert entry.details["actor"]["name"] == "Boss" and entry.details["projectId"] == team.project
    assert entry.details["at"]
    feed = [a["action"] for a in (await team.admin.get("/store/audit")).json() if a.get("projectId") == team.project]
    assert "project_handed_over" in feed


# the first engineer: view only


async def test_the_first_engineer_can_read_everything_published_but_write_nothing(team: Team) -> None:
    await team.finish(team.first, 0)
    evidence_id = (await team.steps_of(team.first))[0]["evidence"][0]["id"]
    # a draft checklist exists too: it stays invisible to him
    async with team.database.sessions() as session, session.begin():
        draft = ProjectChecklist(
            id=uuid.uuid4(), project_id=uuid.UUID(team.project), module_ref="m1", work_type="new", status="draft"
        )
        session.add(draft)
    assert (await team.reassign()).status_code == 200

    first = team.first
    assert next(s["state"] for s in await team.steps_of(first)) == "complete"
    assert (await first.get(f"/projects/{team.project}/work")).status_code == 200
    listed = (await first.get(f"/projects/{team.project}/checklists")).json()
    assert [c["status"] for c in listed] == ["published"]
    view = await first.get(team.url(f"/evidence/{evidence_id}/view"))
    assert view.status_code == 200 and view.headers["content-disposition"].startswith("inline")
    assert (await first.get(team.url(f"/evidence/{evidence_id}/content"))).status_code == 403
    mine = (await first.get("/my/projects")).json()
    assert [(p["number"], p["handed_over"]) for p in mine] == [("PRJ-2026-0042", True)]
    assert mine[0]["handed_over_at"] is not None

    step, other = team.steps[1], team.steps[0]
    body = {"name": "photo.png", "content": b64(PNG)}
    refused = [
        await first.post(team.url(f"/steps/{step}/complete")),
        await first.post(team.url(f"/steps/{step}/untick")),
        await first.post(team.url(f"/steps/{step}/evidence"), json=body),
        await first.delete(team.url(f"/steps/{other}/evidence/{evidence_id}")),
        await first.post(team.url(f"/steps/{step}/comments"), json={"body": "still here"}),
        await first.post(team.checklist_url("/steps"), json={"phase": "installation", "title": "X"}),
        await first.put(team.checklist_url("/order"), json={"step_ids": list(reversed(team.steps))}),
        await first.patch(team.url(f"/steps/{step}"), json={"title": "Renamed"}),
        await first.delete(team.url(f"/steps/{step}")),
        await first.post(team.url(f"/steps/{other}/reset")),
        await first.post(
            f"/projects/{team.project}/reassign", json={"from": team.ids["second"], "to": team.ids["first"]}
        ),
    ]
    assert [r.status_code for r in refused] == [403] * len(refused), [r.text for r in refused]
    steps = await team.steps_of(team.second)  # nothing changed
    assert [s["state"] for s in steps] == ["complete"] + ["pending"] * 4 and steps[1]["comments"] == []


async def test_a_handed_over_engineer_is_refused_with_403_even_while_the_project_is_on_hold(team: Team) -> None:
    assert (await team.reassign()).status_code == 200
    await team.set_status("on_hold")
    assert (await team.first.get(team.url())).status_code == 200  # still readable on hold
    assert (await team.first.post(team.url(f"/steps/{team.steps[0]}/complete"))).status_code == 403
    assert len((await team.first.get("/my/projects")).json()) == 1
    # the current engineer is refused too, because the project is on hold
    assert (await team.second.post(team.url(f"/steps/{team.steps[0]}/complete"))).status_code == 409


@pytest.mark.parametrize("status", ["closed", "cancelled"])
async def test_view_only_access_stays_when_the_project_is_closed_or_cancelled(team: Team, status: str) -> None:
    await team.finish(team.first, 0)
    assert (await team.reassign()).status_code == 200
    await team.set_status(status)
    first = team.first
    for path in (team.url(), f"/projects/{team.project}/checklists", f"/projects/{team.project}/work"):
        assert (await first.get(path)).status_code == 200, path
    assert (await first.get(f"/projects/{team.project}/assignments")).status_code == 200
    assert (await first.get(team.url("/export.csv"))).status_code == 403  # Admin only, as before
    assert (await first.post(team.url(f"/steps/{team.steps[1]}/complete"))).status_code == 403
    mine = (await first.get("/my/projects")).json()
    assert [(p["status"], p["relation"], p["handed_over"]) for p in mine] == [(status, "past", True)]
    # the current engineer and the Admin still read it
    assert (await team.second.get(team.url())).status_code == 200
    assert (await team.admin.get(team.url())).status_code == 200


# who may see and change what


async def test_an_engineer_never_assigned_cannot_see_the_project_at_all(team: Team) -> None:
    assert (await team.reassign()).status_code == 200
    third = team.third
    assert (await third.get("/my/projects")).json() == []
    assert (await third.get(team.url())).status_code == 404
    assert (await third.get(f"/projects/{team.project}/work")).status_code == 404
    assert (await third.get(f"/projects/{team.project}/checklists")).status_code == 404
    assert (await third.post(team.url(f"/steps/{team.steps[0]}/complete"))).status_code == 404
    assert (await third.get("/assignments")).json() == []


async def test_a_plain_removal_leaves_the_project_view_only(team: Team) -> None:
    await team.finish(team.first, 0)
    assert (await team.admin.delete(f"/projects/{team.project}/assignments/{team.ids['first']}")).status_code == 204
    mine = (await team.first.get("/my/projects")).json()
    assert [(p["relation"], p["handed_over"]) for p in mine] == [("past", False)]
    assert (await team.first.get(team.url())).status_code == 200
    assert (await team.first.get(f"/projects/{team.project}/work")).status_code == 200
    assert (await team.first.post(team.url(f"/steps/{team.steps[1]}/complete"))).status_code == 403
    # replacing the whole list without him is a removal too
    await team.assign("second")
    await team.assign()
    assert (await team.second.get(team.url())).status_code == 200
    assert (await team.second.post(team.url(f"/steps/{team.steps[1]}/complete"))).status_code == 403


async def test_a_handover_followed_by_a_plain_removal_leaves_the_project_view_only(team: Team) -> None:
    assert (await team.reassign()).status_code == 200
    await team.assign("first", "second")
    assert (await team.first.post(team.url(f"/steps/{team.steps[0]}/complete"))).status_code == 204  # assigned again
    assert (await team.admin.delete(f"/projects/{team.project}/assignments/{team.ids['first']}")).status_code == 204
    assert (await team.first.get(team.url())).status_code == 200
    assert (await team.first.post(team.url(f"/steps/{team.steps[0]}/untick"))).status_code == 403
    mine = (await team.first.get("/my/projects")).json()
    assert [(p["relation"], p["handed_over"]) for p in mine] == [("past", False)]  # his latest row was a removal


async def test_a_handed_over_engineer_assigned_again_has_full_access(team: Team) -> None:
    await team.finish(team.first, 0)
    assert (await team.reassign()).status_code == 200
    assert (await team.first.post(team.url(f"/steps/{team.steps[1]}/complete"))).status_code == 403
    await team.assign("first", "second")
    await team.finish(team.first, 1)
    assert [p["handed_over"] for p in (await team.first.get("/my/projects")).json()] == [False]
    assert [s["state"] for s in await team.steps_of(team.first)][:2] == ["complete", "complete"]


async def test_publishing_alerts_only_the_engineers_assigned_now(team: Team) -> None:
    await team.assign("first", "third")
    assert (await team.reassign("first", "second")).status_code == 200
    draft = uuid.uuid4()
    async with team.database.sessions() as session, session.begin():
        project_id = uuid.UUID(team.project)
        session.add(ProjectChecklist(id=draft, project_id=project_id, module_ref="m1", work_type="new", status="draft"))
        await session.flush()
        session.add(
            ChecklistStep(
                id=uuid.uuid4(), project_id=project_id, checklist_id=draft, phase="installation", position=1, title="S"
            )
        )
    published = await team.admin.post(f"/projects/{team.project}/checklists/{draft}/publish")
    assert published.status_code == 204
    ready = "Checklist for PRJ-2026-0042 is ready"
    assert ready in await team.alerts(team.second) and ready in await team.alerts(team.third)
    assert ready not in await team.alerts(team.first)  # handed over: view only


# the Admin's refusals


async def test_a_reassignment_that_cannot_be_made_is_refused_and_changes_nothing(team: Team) -> None:
    await make_user(team.database, "gone@test.com", "engineer", active=False)
    users = (await team.admin.get("/users")).json()
    inactive = next(u["id"] for u in users if u["email"] == "gone@test.com")
    admin_id = next(u["id"] for u in users if u["email"] == "boss@test.com")
    await team.assign("first", "third")
    url = f"/projects/{team.project}/reassign"
    cases = [
        ({"from": team.ids["first"], "to": team.ids["first"]}, 400, "same_engineer"),
        ({"from": team.ids["second"], "to": team.ids["third"]}, 404, "not_assigned"),
        ({"from": team.ids["first"], "to": team.ids["third"]}, 409, "already_assigned"),
        ({"from": team.ids["first"], "to": inactive}, 400, "not_an_engineer"),
        ({"from": team.ids["first"], "to": admin_id}, 400, "not_an_engineer"),
        ({"from": team.ids["first"], "to": str(uuid.uuid4())}, 400, "not_an_engineer"),
    ]
    for body, status, code in cases:
        response = await team.admin.post(url, json=body)
        assert (response.status_code, response.json()["code"]) == (status, code), (body, response.text)
    assert await team.active() == {team.ids["first"], team.ids["third"]}
    assert await team.alerts(team.second) == []
    async with team.database.sessions() as session:
        assert (await session.execute(select(AuditLog).where(AuditLog.action == "project_handed_over"))).first() is None


@pytest.mark.parametrize("status", ["on_hold", "closed", "cancelled"])
async def test_only_a_project_in_progress_can_be_reassigned(team: Team, status: str) -> None:
    await team.set_status(status)
    response = await team.reassign()
    assert response.status_code == 409 and response.json()["code"] == "project_locked"
    assert await team.active() == {team.ids["first"]}


async def test_an_engineer_cannot_reassign(team: Team) -> None:
    url = f"/projects/{team.project}/reassign"
    body = {"from": team.ids["first"], "to": team.ids["second"]}
    assert (await team.first.post(url, json=body)).status_code == 403
    assert (await team.third.post(url, json=body)).status_code == 404  # not even visible to him

"""Past projects: an engineer who was ever on a project (handed over, removed, or the project has ended while they were
on it) reads it, view only; an engineer never on it learns nothing; nobody but the Admin and the engineers assigned now
gets alerts or email addresses.

The engineers here are temporary accounts made by each test; nothing depends on any real account or name."""

import uuid
from typing import Any

import httpx
import pytest
from sqlalchemy import select

from app.models import ChecklistEvidence, ChecklistStep, ProjectChecklist
from tests.test_checklist import PNG, b64
from tests.test_handover import Team, team  # noqa: F401  (the fixture)
from tests.test_lookups import BODY as LOOKUP

PAST_KINDS = ["handed_over", "removed", "closed", "cancelled"]


async def make_past(t: Team, kind: str) -> None:
    """Puts engineer `first` in one of the past situations. `second` is the one assigned now."""
    if kind == "handed_over":
        assert (await t.reassign()).status_code == 200
    elif kind == "removed":
        await t.assign("second")
    else:  # the project ends while he is still assigned
        await t.assign("first", "second")
        await t.set_status(kind)


async def work_done(t: Team) -> dict[str, str]:
    """Step 0 finished by `first` with evidence and a comment, and a lookup sheet: something to read afterwards."""
    await t.finish(t.first, 0)
    comment = await t.first.post(t.url(f"/steps/{t.steps[0]}/comments"), json={"body": "Rack is in place."})
    assert comment.status_code == 204
    assert (await t.admin.post(f"/projects/{t.project}/lookups/domain", json=LOOKUP)).status_code == 201
    evidence_id = (await t.steps_of(t.first))[0]["evidence"][0]["id"]
    return {"evidence": evidence_id}


def write_calls(t: Team, evidence_id: str) -> list[tuple[str, str, dict[str, Any] | None]]:
    """Every route an engineer could change something with, as (method, path, body)."""
    step, done = t.steps[1], t.steps[0]
    return [
        ("POST", t.url(f"/steps/{step}/complete"), None),
        ("POST", t.url(f"/steps/{step}/untick"), None),
        ("PUT", t.url(f"/steps/{step}/server-name"), {"name": "Server one"}),
        ("POST", t.url(f"/steps/{step}/skip"), {"reason": "Not needed on this site at all"}),
        ("POST", t.url(f"/steps/{step}/evidence"), {"name": "photo.png", "content": b64(PNG)}),
        ("DELETE", t.url(f"/steps/{done}/evidence/{evidence_id}"), None),
        ("POST", t.url(f"/steps/{step}/comments"), {"body": "Still here"}),
        (
            "POST",
            t.checklist_url("/added-steps"),
            {"title": "Extra", "reason": "A reason of some length", "after_step_id": done},
        ),
        ("PUT", t.url(f"/steps/{step}/position"), {"after_step_id": None}),
        ("DELETE", t.url(f"/steps/{step}"), None),
    ]


async def call(client: httpx.AsyncClient, method: str, path: str, body: dict[str, Any] | None) -> httpx.Response:
    return await client.request(method, path, json=body) if body is not None else await client.request(method, path)


# never assigned


async def test_a_never_assigned_engineer_gets_404_everywhere(team: Team) -> None:  # noqa: F811
    evidence_id = (await work_done(team))["evidence"]
    third = team.third
    for path in (
        team.url(),
        team.url("/export.csv"),
        team.url(f"/evidence/{evidence_id}/view"),
        team.url(f"/evidence/{evidence_id}/content"),
        f"/projects/{team.project}/checklists",
        f"/projects/{team.project}/work",
        f"/projects/{team.project}/lookups/domain",
        f"/projects/{team.project}/assignments",
    ):
        response = await third.get(path)
        assert response.status_code == 404, path
        assert response.json()["code"] == "not_found", path
    for method, path, body in write_calls(team, evidence_id):
        assert (await call(third, method, path, body)).status_code == 404, path
    assert (await third.get("/my/projects")).json() == []
    assert (await third.get("/assignments")).json() == []
    assert (await third.get("/notifications")).json()["items"] == []


# past engineers read everything published, and change nothing


@pytest.mark.parametrize("kind", PAST_KINDS)
async def test_a_past_engineer_reads_the_whole_project(team: Team, kind: str) -> None:  # noqa: F811
    evidence_id = (await work_done(team))["evidence"]
    await make_past(team, kind)
    first = team.first

    steps = await team.steps_of(first)
    assert steps[0]["state"] == "complete"
    assert [c["body"] for c in steps[0]["comments"]] == ["Rack is in place."]
    assert [e["id"] for e in steps[0]["evidence"]] == [evidence_id]
    assert [c["status"] for c in (await first.get(f"/projects/{team.project}/checklists")).json()] == ["published"]
    work = await first.get(f"/projects/{team.project}/work")
    assert work.status_code == 200 and work.json()["project"]["number"] == "PRJ-2026-0042"
    view = await first.get(team.url(f"/evidence/{evidence_id}/view"))
    assert view.status_code == 200 and view.headers["content-disposition"].startswith("inline")
    lookup = (await first.get(f"/projects/{team.project}/lookups/domain")).json()["lookup"]
    assert lookup["version"] == 1 and lookup["warnings"] == []
    # the Admin-only routes stay Admin only
    assert (await first.get(team.url(f"/evidence/{evidence_id}/content"))).status_code == 403
    assert (await first.get(team.url("/export.csv"))).status_code == 403


@pytest.mark.parametrize("kind", PAST_KINDS)
async def test_every_write_of_a_past_engineer_is_refused_and_changes_nothing(team: Team, kind: str) -> None:  # noqa: F811
    evidence_id = (await work_done(team))["evidence"]
    own = await team.first.post(
        team.checklist_url("/added-steps"),
        json={"title": "Mine", "reason": "Added before leaving", "after_step_id": team.steps[0]},
    )
    assert own.status_code == 201, own.text
    await make_past(team, kind)
    before = await team.steps_of(team.admin)

    # not assigned now: 403; still assigned but the project has ended: 409
    expected = 409 if kind in ("closed", "cancelled") else 403
    calls = [
        *write_calls(team, evidence_id),
        ("PUT", team.url(f"/steps/{own.json()['id']}/position"), {"after_step_id": team.steps[1]}),
        ("DELETE", team.url(f"/steps/{own.json()['id']}"), None),
    ]
    for method, path, body in calls:
        response = await call(team.first, method, path, body)
        assert response.status_code == expected, (method, path, response.text)
    lookup = await team.first.post(f"/projects/{team.project}/lookups/domain", json=LOOKUP)
    assert lookup.status_code == 403
    assert await team.steps_of(team.admin) == before


async def test_a_handed_over_engineer_on_a_project_on_hold_reads_but_cannot_write(team: Team) -> None:  # noqa: F811
    await team.finish(team.first, 0)
    await team.assign("first", "second")
    await team.set_status("on_hold")
    assert (await team.first.get(team.url())).status_code == 200
    assert (await team.first.post(team.url(f"/steps/{team.steps[1]}/complete"))).status_code == 409
    mine = (await team.first.get("/my/projects")).json()
    assert [(p["status"], p["relation"]) for p in mine] == [("on_hold", "past")]


# the list of their projects


@pytest.mark.parametrize(
    ("kind", "status", "handed_over"),
    [
        ("handed_over", "in_progress", True),
        ("removed", "in_progress", False),
        ("closed", "closed", False),
        ("cancelled", "cancelled", False),
    ],
)
async def test_my_projects_gives_the_real_status_and_the_relation(
    team: Team,  # noqa: F811
    kind: str,
    status: str,
    handed_over: bool,
) -> None:
    assert [(p["status"], p["relation"]) for p in (await team.first.get("/my/projects")).json()] == [
        ("in_progress", "active")
    ]
    await make_past(team, kind)
    mine = (await team.first.get("/my/projects")).json()
    assert [(p["number"], p["status"], p["relation"], p["handed_over"]) for p in mine] == [
        ("PRJ-2026-0042", status, "past", handed_over)
    ]
    assert (mine[0]["handed_over_at"] is not None) == handed_over
    assert mine[0]["customer_name"] == "Acme Ltd"
    # the engineer assigned now sees it as active, unless the project has ended
    second = (await team.second.get("/my/projects")).json()
    assert [p["relation"] for p in second] == ["past" if kind in ("closed", "cancelled") else "active"]


@pytest.mark.parametrize("kind", PAST_KINDS)
async def test_assigned_again_the_project_is_active_again(team: Team, kind: str) -> None:  # noqa: F811
    await make_past(team, kind)
    if kind in ("closed", "cancelled"):
        await team.set_status("in_progress")
    else:
        await team.assign("first", "second")
    mine = (await team.first.get("/my/projects")).json()
    assert [(p["status"], p["relation"], p["handed_over"]) for p in mine] == [("in_progress", "active", False)]
    assert (await team.first.post(team.url(f"/steps/{team.steps[0]}/complete"))).status_code == 204


# email addresses


@pytest.mark.parametrize("kind", ["handed_over", "removed", "closed"])
async def test_a_past_engineer_gets_the_names_but_no_email_addresses(team: Team, kind: str) -> None:  # noqa: F811
    await make_past(team, kind)
    project = f"/projects/{team.project}/assignments"

    def shown(rows: list[dict[str, Any]]) -> list[tuple[str, str | None]]:
        return sorted((r["full_name"], r["email"]) for r in rows if r["project_id"] == team.project)

    for rows in ((await team.first.get(project)).json(), (await team.first.get("/assignments")).json()):
        assert shown(rows) and all(email is None for _, email in shown(rows))
        assert "Second Engineer" in {name for name, _ in shown(rows)}
    if kind == "closed":
        # the project has ended: everyone on it is past now, so no engineer gets the addresses
        assert all(email is None for _, email in shown((await team.second.get(project)).json()))
    else:
        assert shown((await team.second.get(project)).json()) == [("Second Engineer", "two@test.com")]
        assert shown((await team.second.get("/assignments")).json()) == [("Second Engineer", "two@test.com")]
    assert ("Second Engineer", "two@test.com") in shown((await team.admin.get(project)).json())


# the record store stays closed to engineers


async def test_an_engineer_cannot_use_the_record_store(team: Team) -> None:  # noqa: F811
    evidence_id = (await work_done(team))["evidence"]
    async with team.database.sessions() as session:
        file_id = (
            await session.execute(
                select(ChecklistEvidence.file_id).where(ChecklistEvidence.id == uuid.UUID(evidence_id))
            )
        ).scalar_one()
    for client in (team.first, team.third):  # assigned now, and never assigned
        for method, path in (
            ("GET", "/store/audit"),
            ("GET", "/store/customers"),
            ("GET", "/store/projects"),
            ("GET", f"/store/files/{file_id}/content"),
            ("POST", "/store/counters/counter:customer"),
        ):
            response = await client.request(method, path)
            assert response.status_code == 403, (path, response.text)


# alerts go to the engineers assigned now only


@pytest.mark.parametrize("kind", ["handed_over", "removed"])
async def test_no_alert_reaches_a_past_engineer(team: Team, kind: str) -> None:  # noqa: F811
    await make_past(team, kind)
    before = await team.alerts(team.first)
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
    assert (await team.admin.post(f"/projects/{team.project}/checklists/{draft}/publish")).status_code == 204
    assert (await team.admin.post(f"/projects/{team.project}/lookups/domain", json=LOOKUP)).status_code == 201
    assert await team.alerts(team.first) == before
    after = await team.alerts(team.second)
    assert "Checklist for PRJ-2026-0042 is ready" in after
    assert "Lookup table added for PRJ-2026-0042, Acme Ltd" in after

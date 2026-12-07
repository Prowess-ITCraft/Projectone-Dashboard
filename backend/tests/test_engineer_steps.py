"""Steps an engineer adds to a published checklist: the reason, where they go, who may move them, and the audit trail.

Users are temporary accounts made by the fixture; nothing depends on any real account or name."""

import uuid
from datetime import UTC, datetime
from typing import Any

import httpx
import pytest
from sqlalchemy import select

from app.models import AuditLog, ChecklistStep, ProjectChecklist
from tests.test_checklist import PNG, b64
from tests.test_handover import Team, team  # noqa: F401  (the fixture)

REASON = "The rack needs a second rail kit"


async def add(
    t: Team,
    client: httpx.AsyncClient,
    after: str | None,
    title: str = "Fit the extra rail kit",
    reason: str = REASON,
    **more: Any,
) -> httpx.Response:
    body = {"title": title, "reason": reason, "after_step_id": after, **more}
    return await client.post(t.checklist_url("/added-steps"), json=body)


async def move(t: Team, client: httpx.AsyncClient, step: str, after: str | None) -> httpx.Response:
    return await client.put(t.url(f"/steps/{step}/position"), json={"after_step_id": after})


async def added_id(t: Team, client: httpx.AsyncClient, after: str | None, **kw: Any) -> str:
    response = await add(t, client, after, **kw)
    assert response.status_code == 201, response.text
    return str(response.json()["id"])


def layout(steps: list[dict[str, Any]]) -> dict[str, list[int]]:
    out: dict[str, list[int]] = {}
    for s in steps:
        out.setdefault(s["phase"], []).append(s["position"])
    return out


def assert_no_gaps(steps: list[dict[str, Any]]) -> None:
    for phase, positions in layout(steps).items():
        assert positions == list(range(1, len(positions) + 1)), (phase, positions)


async def titles(t: Team, client: httpx.AsyncClient | None = None) -> list[str]:
    return [s["title"] for s in await t.steps_of(client or t.admin)]


async def audit_rows(t: Team, action: str) -> list[AuditLog]:
    async with t.database.sessions() as session:
        return list((await session.execute(select(AuditLog).where(AuditLog.action == action))).scalars())


# adding


async def test_an_engineer_adds_a_step_in_the_middle_with_a_reason(team: Team) -> None:  # noqa: F811
    new = await added_id(team, team.first, team.steps[0], instructions="  Use the spare rails  ")
    steps = await team.steps_of(team.admin)
    assert await titles(team) == [
        "Rack the server",
        "Fit the extra rail kit",
        "Cable the server",
        "Label the cables",
        "Install the operating system",
        "Harden the system",
    ]
    assert layout(steps) == {"installation": [1, 2, 3, 4], "configuration": [1, 2]}
    added = steps[1]
    assert added["id"] == new and added["state"] == "pending" and added["evidence_required"] is True
    assert added["added_by_name"] == "First Engineer" and added["added_at"] and added["add_reason"] == REASON
    assert added["instructions"] == "Use the spare rails" and added["sop_step_id"] is None
    assert all(s["added_by_id"] is None and s["add_reason"] is None for s in steps if s["id"] != new)
    assert [s["state"] for s in steps] == ["pending"] * 6  # the standard steps are untouched


async def test_the_reason_is_trimmed_and_must_have_ten_characters(team: Team) -> None:  # noqa: F811
    for reason in ("", "   ", "too short", "   too short   ", "123456789"):
        response = await add(team, team.first, team.steps[0], reason=reason)
        assert response.status_code == 400 and response.json()["code"] == "reason_required", reason
    missing = await team.first.post(team.checklist_url("/added-steps"), json={"title": "No reason"})
    assert missing.status_code == 400 and missing.json()["code"] == "reason_required"
    ok = await add(team, team.first, team.steps[0], reason="   0123456789   ")
    assert ok.status_code == 201
    assert (await team.steps_of(team.admin))[1]["add_reason"] == "0123456789"  # stored trimmed
    assert len(await team.steps_of(team.admin)) == 6  # none of the refusals added anything


async def test_the_server_sets_who_added_the_step_and_when(team: Team) -> None:  # noqa: F811
    forged = {"added_by": team.ids["second"], "added_at": "2000-01-01T00:00:00Z", "phase": "configuration"}
    new = await added_id(team, team.first, team.steps[0], **forged)
    step = next(s for s in await team.steps_of(team.admin) if s["id"] == new)
    assert step["added_by_id"] == team.ids["first"] and step["added_by_name"] == "First Engineer"
    assert not step["added_at"].startswith("2000") and step["phase"] == "installation"


async def test_the_new_step_joins_the_phase_of_the_step_it_follows(team: Team) -> None:  # noqa: F811
    start = await added_id(team, team.first, None, title="First of all")
    last_install = await added_id(team, team.first, team.steps[2], title="End of installation")
    last_config = await added_id(team, team.first, team.steps[4], title="End of configuration")
    steps = await team.steps_of(team.admin)
    by_id = {s["id"]: s for s in steps}
    assert (by_id[start]["phase"], by_id[start]["position"]) == ("installation", 1)
    assert (by_id[last_install]["phase"], by_id[last_install]["position"]) == ("installation", 5)
    assert (by_id[last_config]["phase"], by_id[last_config]["position"]) == ("configuration", 3)
    assert_no_gaps(steps)


async def test_a_step_cannot_go_before_a_completed_step(team: Team) -> None:  # noqa: F811
    await team.finish(team.first, 0)
    await team.finish(team.first, 1)
    for after in (None, team.steps[0]):  # the very start, and between the two completed steps
        response = await add(team, team.first, after)
        assert response.status_code == 409 and response.json()["code"] == "before_completed_step", after
    assert len(await team.steps_of(team.admin)) == 5
    assert (await add(team, team.first, team.steps[1])).status_code == 201  # right after the last completed step
    steps = await team.steps_of(team.admin)
    assert [s["state"] for s in steps[:2]] == ["complete", "complete"]
    assert_no_gaps(steps)


async def test_an_added_step_must_be_done_before_the_next_standard_step_opens(team: Team) -> None:  # noqa: F811
    new = await added_id(team, team.first, team.steps[2], title="Extra installation")
    for i in (0, 1, 2):
        await team.finish(team.first, i)
    # the extra step is next: it must be done before the configuration steps open
    assert (await team.first.post(team.url(f"/steps/{team.steps[3]}/complete"))).status_code == 409
    assert (await team.first.post(team.url(f"/steps/{new}/complete"))).status_code == 204


async def test_a_draft_checklist_refuses_an_added_step(team: Team) -> None:  # noqa: F811
    draft = uuid.uuid4()
    async with team.database.sessions() as session, session.begin():
        session.add(
            ProjectChecklist(
                id=draft, project_id=uuid.UUID(team.project), module_ref="m1", work_type="new", status="draft"
            )
        )
    response = await team.first.post(
        f"/projects/{team.project}/checklists/{draft}/added-steps", json={"title": "X", "reason": REASON}
    )
    assert response.status_code == 404
    async with team.database.sessions() as session:
        steps = (await session.execute(select(ChecklistStep).where(ChecklistStep.checklist_id == draft))).all()
    assert steps == []


@pytest.mark.parametrize("status", ["on_hold", "closed", "cancelled"])
async def test_a_project_that_is_not_in_progress_refuses_an_added_step(team: Team, status: str) -> None:  # noqa: F811
    own = await added_id(team, team.first, team.steps[0])
    await team.set_status(status)
    refused = await add(team, team.first, team.steps[0])
    assert refused.status_code == 409 and refused.json()["code"] == "project_locked"
    assert (await move(team, team.first, own, None)).status_code == 409
    assert (await team.steps_of(team.admin))[1]["id"] == own


async def test_a_handed_over_engineer_cannot_add_or_move_a_step(team: Team) -> None:  # noqa: F811
    own = await added_id(team, team.first, team.steps[0])
    assert (await team.reassign()).status_code == 200
    assert (await add(team, team.first, team.steps[0])).status_code == 403
    assert (await move(team, team.first, own, team.steps[2])).status_code == 403
    assert (await team.first.get(team.url())).status_code == 200  # he can still read it
    assert len(await team.steps_of(team.admin)) == 6


async def test_an_engineer_who_is_not_assigned_cannot_add_or_see(team: Team) -> None:  # noqa: F811
    own = await added_id(team, team.first, team.steps[0])
    assert (await add(team, team.third, team.steps[0])).status_code == 404
    assert (await move(team, team.third, own, None)).status_code == 404
    await team.assign()  # removed from the project: view only
    assert (await add(team, team.first, team.steps[0])).status_code == 403


async def test_an_admin_cannot_use_the_engineer_route_but_adds_with_the_existing_one(team: Team) -> None:  # noqa: F811
    assert (await add(team, team.admin, team.steps[0])).status_code == 403
    assert (
        await team.admin.post(team.checklist_url("/steps"), json={"phase": "installation", "title": "Admin step"})
    ).status_code == 201


# who may change what


async def test_an_engineer_cannot_edit_delete_or_move_standard_steps(team: Team) -> None:  # noqa: F811
    own = await added_id(team, team.first, team.steps[0])
    standard = team.steps[1]
    assert (await team.first.patch(team.url(f"/steps/{standard}"), json={"title": "Renamed"})).status_code == 403
    assert (await team.first.delete(team.url(f"/steps/{standard}"))).status_code == 403
    assert (await move(team, team.first, standard, None)).status_code == 403
    # not even the step he added himself can be edited, which keeps the reason as he gave it
    assert (await team.first.patch(team.url(f"/steps/{own}"), json={"add_reason": "changed"})).status_code == 403
    assert (await team.first.patch(team.url(f"/steps/{own}"), json={"title": "Renamed"})).status_code == 403
    assert (await team.first.put(team.checklist_url("/order"), json={"step_ids": team.steps})).status_code == 403
    steps = await team.steps_of(team.admin)
    assert steps[1]["title"] == "Fit the extra rail kit" and steps[1]["add_reason"] == REASON
    assert next(s["title"] for s in steps if s["added_by_id"] is None) == "Rack the server"


async def test_an_engineer_cannot_move_a_step_another_engineer_added(team: Team) -> None:  # noqa: F811
    await team.assign("first", "second")
    theirs = await added_id(team, team.second, team.steps[0])
    assert (await move(team, team.first, theirs, team.steps[2])).status_code == 403
    assert (await move(team, team.second, theirs, team.steps[2])).status_code == 204


# moving


async def test_an_engineer_moves_his_own_step_and_positions_stay_consistent(team: Team) -> None:  # noqa: F811
    new = await added_id(team, team.first, team.steps[0])
    assert (await move(team, team.first, new, team.steps[2])).status_code == 204
    assert await titles(team) == [
        "Rack the server",
        "Cable the server",
        "Label the cables",
        "Fit the extra rail kit",
        "Install the operating system",
        "Harden the system",
    ]
    assert layout(await team.steps_of(team.admin)) == {"installation": [1, 2, 3, 4], "configuration": [1, 2]}
    # across the phase boundary: it follows a configuration step, so it joins that phase
    assert (await move(team, team.first, new, team.steps[3])).status_code == 204
    steps = await team.steps_of(team.admin)
    moved = next(s for s in steps if s["id"] == new)
    assert (moved["phase"], moved["position"]) == ("configuration", 2)
    assert layout(steps) == {"installation": [1, 2, 3], "configuration": [1, 2, 3]}
    # to the very start
    assert (await move(team, team.first, new, None)).status_code == 204
    steps = await team.steps_of(team.admin)
    assert (steps[0]["id"], steps[0]["phase"], steps[0]["position"]) == (new, "installation", 1)
    assert_no_gaps(steps)
    assert (await move(team, team.first, new, new)).status_code == 400  # it cannot follow itself
    assert (await move(team, team.first, new, str(uuid.uuid4()))).status_code == 404


async def test_a_step_cannot_be_moved_before_a_completed_step_or_once_it_is_complete(team: Team) -> None:  # noqa: F811
    await team.finish(team.first, 0)
    await team.finish(team.first, 1)
    new = await added_id(team, team.first, team.steps[1])
    other = await added_id(team, team.first, new, title="Another extra step")
    for after in (None, team.steps[0]):
        refused = await move(team, team.first, other, after)
        assert refused.status_code == 409 and refused.json()["code"] == "before_completed_step"
    assert (await team.first.post(team.url(f"/steps/{new}/complete"))).status_code == 204
    assert (
        await team.first.post(team.url(f"/steps/{new}/evidence"), json={"name": "a.png", "content": b64(PNG)})
    ).status_code == 204
    assert (await team.first.post(team.url(f"/steps/{new}/complete"))).status_code == 204
    done = await move(team, team.first, new, other)
    assert done.status_code == 409 and done.json()["code"] == "step_complete"
    assert_no_gaps(await team.steps_of(team.admin))


# working the added step


async def test_the_added_step_needs_evidence_like_any_other(team: Team) -> None:  # noqa: F811
    new = await added_id(team, team.first, team.steps[0])
    steps = await team.steps_of(team.first)
    assert [(s["title"], s["locked"]) for s in steps][:3] == [
        ("Rack the server", False),
        ("Fit the extra rail kit", True),  # standard order applies: the step before it comes first
        ("Cable the server", True),
    ]
    await team.finish(team.first, 0)
    url = team.url(f"/steps/{new}")
    assert (await team.first.post(f"{url}/complete")).status_code == 204  # marked done, awaits evidence
    refused = await team.first.post(f"{url}/complete")
    assert refused.status_code == 409 and refused.json()["code"] == "evidence_required"
    assert (await team.first.post(f"{url}/comments", json={"body": "Rails fitted"})).status_code == 204
    assert (
        await team.first.post(f"{url}/evidence", json={"name": "rails.png", "content": b64(PNG)})
    ).status_code == 204
    assert (await team.first.post(f"{url}/complete")).status_code == 204
    step = next(s for s in await team.steps_of(team.first) if s["id"] == new)
    assert step["state"] == "complete" and step["completed_by_name"] == "First Engineer"
    assert len(step["evidence"]) == 1 and [c["body"] for c in step["comments"]] == ["Rails fitted"]
    # the standard step after it is open only now
    assert next(s for s in await team.steps_of(team.first) if s["title"] == "Cable the server")["locked"] is False


async def test_the_engineer_who_takes_over_sees_the_added_steps_and_why(team: Team) -> None:  # noqa: F811
    new = await added_id(team, team.first, team.steps[0])
    assert (await team.reassign()).status_code == 200
    seen = next(s for s in await team.steps_of(team.second) if s["id"] == new)
    assert (seen["added_by_name"], seen["add_reason"], seen["title"]) == (
        "First Engineer",
        REASON,
        "Fit the extra rail kit",
    )
    assert seen["added_at"]
    assert (await move(team, team.second, new, team.steps[2])).status_code == 403  # not his step
    mine = await added_id(team, team.second, team.steps[1], title="Second engineer step")
    assert next(s for s in await team.steps_of(team.first) if s["id"] == mine)["added_by_name"] == "Second Engineer"
    await team.finish(team.second, 0)
    assert (await team.second.post(team.url(f"/steps/{new}/complete"))).status_code == 204  # he can work it


# the Admin


async def test_the_admin_sees_the_reason_and_can_edit_move_and_delete_any_added_step(team: Team) -> None:  # noqa: F811
    new = await added_id(team, team.first, team.steps[0])
    other = await added_id(team, team.first, team.steps[1], title="Second extra")
    seen = next(s for s in await team.steps_of(team.admin) if s["id"] == new)
    assert seen["add_reason"] == REASON and seen["added_by_name"] == "First Engineer"

    edited = await team.admin.patch(
        team.url(f"/steps/{new}"), json={"title": "Fit rail kit", "instructions": "Both rails", "add_reason": "hijack"}
    )
    assert edited.status_code == 204
    seen = next(s for s in await team.steps_of(team.admin) if s["id"] == new)
    assert (seen["title"], seen["instructions"], seen["add_reason"]) == ("Fit rail kit", "Both rails", REASON)

    assert (await move(team, team.admin, other, None)).status_code == 204
    assert (await team.steps_of(team.admin))[0]["id"] == other
    assert (await team.admin.delete(team.url(f"/steps/{new}"))).status_code == 204
    steps = await team.steps_of(team.admin)
    assert new not in {s["id"] for s in steps}
    assert_no_gaps(steps)
    await team.set_status("on_hold")  # the status guard applies to the Admin too
    assert (await move(team, team.admin, other, team.steps[0])).status_code == 409
    assert (await team.admin.delete(team.url(f"/steps/{other}"))).status_code == 409
    assert (await team.admin.patch(team.url(f"/steps/{other}"), json={"title": "Late"})).status_code == 409


# the audit log


async def test_every_add_move_edit_delete_and_reorder_is_in_the_audit_log(team: Team) -> None:  # noqa: F811
    new = await added_id(team, team.first, team.steps[0])
    assert (await move(team, team.first, new, team.steps[2])).status_code == 204
    assert (await team.admin.patch(team.url(f"/steps/{new}"), json={"title": "Renamed"})).status_code == 204
    assert (
        await team.admin.put(
            team.checklist_url("/order"),
            json={"step_ids": list(reversed([s["id"] for s in await team.steps_of(team.admin)]))},
        )
    ).status_code == 204
    assert (await team.admin.delete(team.url(f"/steps/{new}"))).status_code == 204

    added = [
        r
        for r in await audit_rows(team, "checklist_step_added")
        if r.details and r.details.get("addedBy") == "engineer"
    ]
    assert len(added) == 1 and added[0].details is not None
    d = added[0].details
    assert d["actor"]["name"] == "First Engineer" and d["stepId"] == new and d["reason"] == REASON
    assert d["to"] == {"phase": "installation", "position": 2} and d["afterStepId"] == team.steps[0]

    moved = await audit_rows(team, "checklist_step_moved")
    assert len(moved) == 1 and moved[0].details is not None
    d = moved[0].details
    assert d["actor"]["name"] == "First Engineer" and d["stepId"] == new
    assert d["from"] == {"phase": "installation", "position": 2} and d["to"] == {"phase": "installation", "position": 4}

    edited = await audit_rows(team, "checklist_step_edited")
    assert len(edited) == 1 and edited[0].details is not None and edited[0].details["actor"]["name"] == "Boss"
    assert edited[0].details["fields"] == ["title"]

    reordered = await audit_rows(team, "checklist_reordered")
    assert len(reordered) == 1 and reordered[0].details is not None
    assert reordered[0].details["actor"]["name"] == "Boss" and reordered[0].details["moved"]
    assert {"stepId", "from", "to"} <= set(reordered[0].details["moved"][0])

    deleted = await audit_rows(team, "checklist_step_deleted")
    assert len(deleted) == 1 and deleted[0].details is not None
    assert deleted[0].details["actor"]["name"] == "Boss" and deleted[0].details["addedBy"] == team.ids["first"]


async def test_a_refused_add_or_move_leaves_no_audit_entry(team: Team) -> None:  # noqa: F811
    assert (await add(team, team.first, team.steps[0], reason="short")).status_code == 400
    assert (await add(team, team.third, team.steps[0])).status_code == 404
    assert await audit_rows(team, "checklist_step_moved") == []
    assert [
        r for r in await audit_rows(team, "checklist_step_added") if (r.details or {}).get("addedBy") == "engineer"
    ] == []


# deleting a step he added, while it is untouched


async def test_an_engineer_deletes_his_own_untouched_step_and_the_gap_closes(team: Team) -> None:  # noqa: F811
    await team.finish(team.first, 0)
    new = await added_id(team, team.first, team.steps[0])
    before = await team.steps_of(team.first)
    assert [s["locked"] for s in before][:3] == [False, False, True]  # the added step holds up "Cable the server"
    assert (await team.first.delete(team.url(f"/steps/{new}"))).status_code == 204
    steps = await team.steps_of(team.admin)
    assert new not in {s["id"] for s in steps}
    assert await titles(team) == [
        "Rack the server",
        "Cable the server",
        "Label the cables",
        "Install the operating system",
        "Harden the system",
    ]
    assert layout(steps) == {"installation": [1, 2, 3], "configuration": [1, 2]}
    after = await team.steps_of(team.first)
    assert next(s for s in after if s["title"] == "Cable the server")["locked"] is False  # open again
    assert (await team.first.delete(team.url(f"/steps/{new}"))).status_code == 404


async def test_a_step_with_evidence_a_comment_progress_or_completion_cannot_be_deleted(team: Team) -> None:  # noqa: F811
    body = {"name": "a.png", "content": b64(PNG)}
    first = await added_id(team, team.first, None, title="Has evidence")
    second = await added_id(team, team.first, first, title="Has a comment")
    third = await added_id(team, team.first, second, title="Has progress")
    # marked done and holding evidence
    assert (await team.first.post(team.url(f"/steps/{first}/complete"))).status_code == 204
    assert (await team.first.delete(team.url(f"/steps/{first}"))).status_code == 409  # awaiting evidence: started
    assert (await team.first.post(team.url(f"/steps/{first}/evidence"), json=body)).status_code == 204
    refused = await team.first.delete(team.url(f"/steps/{first}"))
    assert refused.status_code == 409 and refused.json()["code"] == "step_in_use"
    # completed
    assert (await team.first.post(team.url(f"/steps/{first}/complete"))).status_code == 204
    completed = await team.first.delete(team.url(f"/steps/{first}"))
    assert completed.status_code == 409 and completed.json()["code"] == "step_in_use"
    # a comment (the step is open now that the one before it is complete)
    assert (await team.first.post(team.url(f"/steps/{second}/comments"), json={"body": "Note"})).status_code == 204
    commented = await team.first.delete(team.url(f"/steps/{second}"))
    assert commented.status_code == 409 and commented.json()["code"] == "step_in_use"
    # progress set by the Admin counts as started too
    assert (await team.admin.patch(team.url(f"/steps/{third}"), json={"progress": 40})).status_code == 204
    assert (await team.first.delete(team.url(f"/steps/{third}"))).status_code == 409
    assert {first, second, third} <= {s["id"] for s in await team.steps_of(team.admin)}


async def test_an_engineer_cannot_delete_standard_or_another_engineers_step(team: Team) -> None:  # noqa: F811
    await team.assign("first", "second")
    theirs = await added_id(team, team.second, team.steps[0])
    assert (await team.first.delete(team.url(f"/steps/{theirs}"))).status_code == 403
    assert (await team.first.delete(team.url(f"/steps/{team.steps[1]}"))).status_code == 403
    assert (await team.second.delete(team.url(f"/steps/{team.steps[1]}"))).status_code == 403
    assert len(await team.steps_of(team.admin)) == 6
    assert (await team.second.delete(team.url(f"/steps/{theirs}"))).status_code == 204  # his own: fine


async def test_a_handed_over_unassigned_or_held_project_refuses_the_delete(team: Team) -> None:  # noqa: F811
    own = await added_id(team, team.first, team.steps[0])
    assert (await team.third.delete(team.url(f"/steps/{own}"))).status_code == 404  # never assigned
    await team.set_status("on_hold")
    held = await team.first.delete(team.url(f"/steps/{own}"))
    assert held.status_code == 409 and held.json()["code"] == "project_locked"
    await team.set_status("in_progress")
    assert (await team.reassign()).status_code == 200
    assert (await team.first.delete(team.url(f"/steps/{own}"))).status_code == 403  # view only now
    assert own in {s["id"] for s in await team.steps_of(team.admin)}
    # the engineer who took over did not add it, so he cannot delete it either; the Admin can
    assert (await team.second.delete(team.url(f"/steps/{own}"))).status_code == 403
    assert (await team.admin.delete(team.url(f"/steps/{own}"))).status_code == 204


async def test_a_step_on_a_draft_checklist_cannot_be_deleted_by_an_engineer(team: Team) -> None:  # noqa: F811
    draft, step = uuid.uuid4(), uuid.uuid4()
    async with team.database.sessions() as session, session.begin():
        project = uuid.UUID(team.project)
        session.add(ProjectChecklist(id=draft, project_id=project, module_ref="m1", work_type="new", status="draft"))
        await session.flush()
        session.add(
            ChecklistStep(
                id=step,
                project_id=project,
                checklist_id=draft,
                phase="installation",
                position=1,
                title="Draft step",
                added_by=uuid.UUID(team.ids["first"]),
                added_at=datetime.now(UTC),
                add_reason="Written into a draft directly",
            )
        )
    assert (await team.first.delete(team.url(f"/steps/{step}"))).status_code == 404


async def test_deleting_an_added_step_is_audited_with_its_reason_and_old_position(team: Team) -> None:  # noqa: F811
    new = await added_id(team, team.first, team.steps[0])
    assert (await team.first.delete(team.url(f"/steps/{new}"))).status_code == 204
    rows = await audit_rows(team, "checklist_step_deleted")
    assert len(rows) == 1 and rows[0].details is not None
    d = rows[0].details
    assert d["actor"]["name"] == "First Engineer" and d["stepId"] == new
    assert d["reason"] == REASON and d["from"] == {"phase": "installation", "position": 2}
    assert d["addedBy"] == team.ids["first"] and rows[0].subject_label == "Fit the extra rail kit"
    # refused deletes write nothing
    assert (await team.first.delete(team.url(f"/steps/{team.steps[1]}"))).status_code == 403
    assert len(await audit_rows(team, "checklist_step_deleted")) == 1

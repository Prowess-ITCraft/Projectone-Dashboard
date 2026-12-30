"""The review of finished steps: who decides, what is kept, who is alerted, and two people acting at once."""

import asyncio
import uuid
from typing import Any

import httpx
import pytest
from sqlalchemy import func, select, update

from app.db import Database
from app.models import AuditLog, ChecklistStep, StoredFile, User
from tests.conftest import Clients
from tests.test_accounts_and_access import make_user, signed_in
from tests.test_checklist import PNG, b64
from tests.test_handover import Team
from tests.test_handover import team as team

WHY = "The photo does not show the serial number"


class Desk:
    """The team's project with its five steps, and the Admin's decisions on them."""

    def __init__(self, team: Team):
        self.team = team

    async def step(self, index: int, client: httpx.AsyncClient | None = None) -> dict[str, Any]:
        steps = await self.team.steps_of(client or self.team.first)
        return next(s for s in steps if s["id"] == self.team.steps[index])

    async def decide(
        self,
        index: int,
        decision: str,
        *,
        attempt: int = 1,
        reason: str | None = None,
        by: httpx.AsyncClient | None = None,
    ) -> httpx.Response:
        body: dict[str, Any] = {"attempt": attempt} | ({} if reason is None else {"reason": reason})
        return await (by or self.team.admin).post(
            self.team.url(f"/steps/{self.team.steps[index]}/{decision}"), json=body
        )

    async def ok(self, index: int, decision: str, **kwargs: Any) -> None:
        response = await self.decide(index, decision, **kwargs)
        assert response.status_code == 204, response.text

    async def approve_all(self, *pairs: tuple[int, int], by: httpx.AsyncClient | None = None) -> httpx.Response:
        body = {"steps": [{"step_id": self.team.steps[i], "attempt": attempt} for i, attempt in pairs]}
        return await (by or self.team.admin).post(self.team.checklist_url("/approve-all"), json=body)

    async def summary(self) -> dict[str, Any]:
        (one,) = (await self.team.admin.get(f"/projects/{self.team.project}/checklists")).json()
        return dict(one)

    async def finish(self, *indexes: int) -> None:
        for i in indexes:
            await self.team.finish(self.team.first, i)

    async def alerts(self, client: httpx.AsyncClient, kind: str) -> list[str]:
        items = (await client.get("/notifications")).json()["items"]
        return [n["message"] for n in items if n["type"] == kind]

    async def log(self, action: str) -> list[AuditLog]:
        async with self.team.database.sessions() as session:
            query = select(AuditLog).where(AuditLog.action == action).order_by(AuditLog.at)
            return list((await session.execute(query)).scalars())


@pytest.fixture
async def desk(team: Team) -> Desk:
    return Desk(team)


# waiting


async def test_a_finished_step_waits_for_review_and_the_next_one_is_open_at_once(desk: Desk) -> None:
    assert (await desk.step(0))["review_status"] is None
    await desk.finish(0)
    assert (await desk.step(0))["review_status"] == "waiting"
    assert (await desk.step(1))["locked"] is False
    await desk.finish(1)


async def test_a_step_the_engineer_added_is_reviewed_too(desk: Desk) -> None:
    team = desk.team
    body = {"title": "Earth the rack", "reason": "The rack has no earthing", "after_step_id": None}
    made = await team.first.post(team.checklist_url("/added-steps"), json=body)
    assert made.status_code == 201
    team.steps.insert(0, made.json()["id"])
    await desk.finish(0)
    assert (await desk.step(0))["review_status"] == "waiting"
    await desk.ok(0, "reject", reason=WHY)
    # sent back is not untouched: it can be neither moved nor deleted
    url = team.url(f"/steps/{team.steps[0]}")
    assert (await team.first.delete(url)).status_code == 409
    assert (await team.first.put(f"{url}/position", json={"after_step_id": team.steps[1]})).status_code == 409


# who decides, and when


async def test_only_an_admin_decides(desk: Desk) -> None:
    await desk.finish(0)
    for client, status in ((desk.team.first, 403), (desk.team.second, 404)):
        for decision in ("approve", "reject", "undo-approval"):
            assert (await desk.decide(0, decision, reason=WHY, by=client)).status_code == status
        assert (await desk.approve_all((0, 1), by=client)).status_code == status
        assert (await client.get("/reviews/waiting")).status_code == 403
    assert (await desk.step(0))["review_status"] == "waiting"


async def test_nothing_is_decided_unless_the_project_is_in_progress(desk: Desk) -> None:
    await desk.finish(0, 1)
    await desk.ok(1, "approve")
    assert len((await desk.team.admin.get("/reviews/waiting")).json()) == 1
    for status in ("on_hold", "closed", "cancelled"):
        await desk.team.set_status(status)
        for index, decision in ((0, "approve"), (0, "reject"), (1, "undo-approval")):
            refused = await desk.decide(index, decision, reason=WHY)
            assert refused.status_code == 409 and refused.json()["code"] == "project_locked"
        assert (await desk.approve_all((0, 1))).status_code == 409
        assert (await desk.team.admin.get("/reviews/waiting")).json() == []
    await desk.team.set_status("in_progress")
    assert len((await desk.team.admin.get("/reviews/waiting")).json()) == 1


async def test_only_a_waiting_step_is_approved_or_sent_back(desk: Desk) -> None:
    for decision in ("approve", "reject", "undo-approval"):
        refused = await desk.decide(0, decision, reason=WHY)
        assert refused.status_code == 409 and refused.json()["message"] == "This step is not finished yet."
    await desk.finish(0)
    await desk.ok(0, "approve")
    for decision in ("approve", "reject"):
        refused = await desk.decide(0, decision, reason=WHY)
        assert refused.status_code == 409 and refused.json()["message"] == "This step is already approved."


async def test_sending_back_and_undoing_need_a_reason(desk: Desk) -> None:
    await desk.finish(0)
    for reason in (None, "", "   "):
        refused = await desk.decide(0, "reject", reason=reason)
        assert refused.status_code == 400 and refused.json()["code"] == "reason_required"
    await desk.ok(0, "approve")
    assert (await desk.decide(0, "undo-approval", reason=" ")).status_code == 400
    assert (await desk.step(0))["review_status"] == "approved"


# sent back


async def test_a_sent_back_step_is_redone_with_new_evidence_and_the_old_work_is_kept(desk: Desk) -> None:
    team = desk.team
    await desk.finish(0, 1, 2)
    comment = {"body": "Taken in the dark"}
    assert (await team.first.post(team.url(f"/steps/{team.steps[0]}/comments"), json=comment)).status_code == 204
    await desk.ok(0, "reject", reason=f"  {WHY}  ")

    back = await desk.step(0)
    assert (back["state"], back["done"], back["progress"], back["attempt"]) == ("pending", False, 0, 2)
    assert back["review_status"] == "sent_back" and back["locked"] is False
    assert back["evidence"] == [] and len(back["earlier_evidence"]) == 1
    (review,) = back["reviews"]
    assert (review["decision"], review["reason"], review["decided_by_name"]) == ("sent_back", WHY, "Boss")
    assert review["submitted_by_name"] == "First Engineer" and review["submitted_at"] and review["attempt"] == 1
    assert [s["state"] for s in await team.steps_of(team.first)][1:3] == ["complete", "complete"]
    # it holds up nothing: the next open step can be started first
    assert (await desk.step(3))["locked"] is False

    url = team.url(f"/steps/{team.steps[0]}")
    old = back["earlier_evidence"][0]
    assert (await team.first.post(f"{url}/complete")).status_code == 204
    missing = await team.first.post(f"{url}/complete")
    assert missing.status_code == 409 and missing.json()["code"] == "evidence_required"  # the old file does not count
    assert (await team.first.delete(f"{url}/evidence/{old['id']}")).status_code == 403
    file = {"name": "new.png", "content": b64(PNG)}
    assert (await team.first.post(f"{url}/evidence", json=file)).status_code == 204
    # starting over, by the engineer or by the Admin, takes only the new file
    for client, tail in ((team.first, "untick"), (team.admin, "reset")):
        assert (await client.post(f"{url}/{tail}")).status_code == 204
        again = await desk.step(0)
        assert again["evidence"] == [] and again["review_status"] == "sent_back"
        assert [e["id"] for e in again["earlier_evidence"]] == [old["id"]]
        assert (await team.first.post(f"{url}/complete")).status_code == 204
        assert (await team.first.post(f"{url}/evidence", json=file)).status_code == 204
    assert (await team.first.post(f"{url}/complete")).status_code == 204

    done = await desk.step(0)
    assert (done["state"], done["review_status"], done["attempt"]) == ("complete", "waiting", 2)
    assert [e["name"] for e in done["evidence"]] == ["new.png"]
    assert [c["body"] for c in done["comments"]] == ["Taken in the dark"]
    # the file of the first try still opens, for the Admin and the engineer
    for client in (team.admin, team.first):
        assert (await client.get(team.url(f"/evidence/{old['id']}/view"))).status_code == 200
    await desk.ok(0, "approve", attempt=2)
    assert [(r["attempt"], r["decision"]) for r in (await desk.step(0))["reviews"]] == [
        (1, "sent_back"),
        (2, "approved"),
    ]


async def test_the_step_right_before_the_next_one_does_not_hold_it_up_when_sent_back(desk: Desk) -> None:
    await desk.finish(0)
    await desk.ok(0, "reject", reason=WHY)
    await desk.finish(1)
    assert (await desk.step(2))["locked"] is False


async def test_a_started_step_after_it_keeps_its_evidence(desk: Desk) -> None:
    team = desk.team
    await desk.finish(0)
    assert (await team.first.post(team.url(f"/steps/{team.steps[1]}/complete"))).status_code == 204
    await desk.ok(0, "reject", reason=WHY)
    assert (await desk.step(1))["state"] == "awaiting_evidence"


# undoing an approval


async def test_an_approval_is_undone_and_the_step_waits_again(desk: Desk) -> None:
    await desk.finish(0)
    await desk.ok(0, "approve")
    await desk.ok(0, "undo-approval", reason="Approved the wrong step")
    step = await desk.step(0)
    assert (step["review_status"], step["state"], step["attempt"]) == ("waiting", "complete", 1)
    assert len(step["evidence"]) == 1
    assert [r["decision"] for r in step["reviews"]] == ["approved", "approval_undone"]
    assert step["reviews"][1]["reason"] == "Approved the wrong step"
    await desk.ok(0, "reject", reason=WHY)


# a whole checklist


async def test_a_checklist_is_approved_only_when_every_step_is(desk: Desk) -> None:
    await desk.finish(0, 1, 2, 3)
    done = await desk.approve_all((0, 1), (1, 1), (2, 1), (3, 1))
    assert done.status_code == 204, done.text
    before = await desk.summary()
    assert (before["steps_done"], before["steps_approved"], before["steps_waiting"]) == (4, 4, 0)
    assert before["approved"] is False
    await desk.finish(4)
    assert (await desk.summary())["approved"] is False
    await desk.ok(4, "approve")
    assert (await desk.summary())["approved"] is True
    mine = (await desk.team.first.get("/my/projects")).json()[0]
    assert (mine["steps_done"], mine["steps_approved"], mine["steps_waiting"]) == (5, 5, 0)
    await desk.ok(4, "undo-approval", reason="One more look")
    assert (await desk.summary())["approved"] is False


async def test_approve_all_takes_every_listed_step_or_none(desk: Desk) -> None:
    await desk.finish(0, 1)
    refused = await desk.approve_all((0, 1), (1, 1), (2, 1))  # the third is not finished
    assert refused.status_code == 409
    assert (await desk.summary())["steps_approved"] == 0
    team = desk.team
    stranger = {"steps": [{"step_id": str(uuid.uuid4()), "attempt": 1}]}
    assert (await team.admin.post(team.checklist_url("/approve-all"), json=stranger)).status_code == 404
    assert (await team.admin.post(team.checklist_url("/approve-all"), json={"steps": []})).status_code == 422
    # a step that was finished after the Admin confirmed stays waiting
    assert (await desk.approve_all((0, 1))).status_code == 204
    assert (await desk.step(1))["review_status"] == "waiting"
    assert len(await desk.log("checklist_step_approved")) == 1


async def test_the_dashboard_list_names_the_project_and_the_checklist(desk: Desk) -> None:
    assert (await desk.team.admin.get("/reviews/waiting")).json() == []
    await desk.finish(0, 1)
    await desk.ok(0, "approve")
    (row,) = (await desk.team.admin.get("/reviews/waiting")).json()
    assert (row["project_number"], row["customer_name"]) == ("PRJ-2026-0042", "Acme Ltd")
    assert row["checklist_id"] == desk.team.checklist_id and row["waiting_since"]
    counts = ("step_count", "steps_done", "steps_waiting", "steps_approved")
    assert [row[k] for k in counts] == [5, 2, 1, 1]


# alerts


async def test_active_admins_are_alerted_once_when_every_step_is_done(
    desk: Desk, make_client: Clients, database: Database
) -> None:
    await make_user(database, "second.boss@test.com", "admin")
    gone = await make_user(database, "gone.boss@test.com", "admin")
    other = await signed_in(make_client, "second.boss@test.com")
    async with database.sessions() as session, session.begin():
        await session.execute(update(User).where(User.id == gone).values(is_active=False))
    await desk.finish(0, 1, 2, 3)
    assert await desk.alerts(desk.team.admin, "checklist_ready") == []
    await desk.finish(4)
    for admin in (desk.team.admin, other):
        (message,) = await desk.alerts(admin, "checklist_ready")
        assert "PRJ-2026-0042" in message
    assert await desk.alerts(desk.team.first, "checklist_ready") == []
    async with database.sessions() as session, session.begin():
        await session.execute(update(User).where(User.id == gone).values(is_active=True))
    left = await signed_in(make_client, "gone.boss@test.com")
    assert await desk.alerts(left, "checklist_ready") == []  # not active at the time

    # sent-back work done again alerts them again, and the first alert is not repeated
    await desk.ok(1, "reject", reason=WHY)
    await desk.finish(1)
    for admin in (desk.team.admin, other):
        (message,) = await desk.alerts(admin, "step_resubmitted")
        assert "Cable the server" in message
        assert len(await desk.alerts(admin, "checklist_ready")) == 1


async def test_only_the_engineers_assigned_now_are_alerted_when_a_step_is_sent_back(desk: Desk) -> None:
    team = desk.team
    await desk.finish(0)
    await team.reassign()  # first hands over to second
    await desk.ok(0, "reject", reason=WHY)
    (message,) = await desk.alerts(team.second, "step_sent_back")
    assert "Rack the server" in message and WHY in message
    for client in (team.first, team.third, team.admin):
        assert await desk.alerts(client, "step_sent_back") == []

    # the past engineer sees the decision and can change nothing; it is not theirs to redo
    assert (await desk.step(0))["review_status"] == "sent_back"
    assert (await team.first.post(team.url(f"/steps/{team.steps[0]}/complete"))).status_code == 403
    assert (await team.first.get("/my/projects")).json()[0]["sent_back"] == []
    (back,) = (await team.second.get("/my/projects")).json()[0]["sent_back"]
    assert (back["title"], back["reason"], back["number"]) == ("Rack the server", WHY, 1)
    assert back["checklist_id"] == team.checklist_id and back["sent_back_by_name"] == "Boss"
    await team.finish(team.second, 0)
    assert (await team.second.get("/my/projects")).json()[0]["sent_back"] == []


# the log


async def test_every_decision_is_in_the_audit_log(desk: Desk) -> None:
    await desk.finish(0, 1)
    assert (await desk.approve_all((0, 1), (1, 1))).status_code == 204
    await desk.ok(0, "undo-approval", reason="Wrong step")
    await desk.ok(0, "reject", reason=WHY)
    assert {e.subject_label for e in await desk.log("checklist_step_approved")} == {
        "Rack the server",
        "Cable the server",
    }
    (undone,) = await desk.log("checklist_step_approval_undone")
    (sent,) = await desk.log("checklist_step_sent_back")
    assert (undone.reason, sent.reason) == ("Wrong step", WHY)
    assert sent.actor_label == "Boss, admin"
    assert sent.details and sent.details["stepId"] == desk.team.steps[0] and sent.details["attempt"] == 1
    refused = await desk.decide(0, "approve")
    assert refused.status_code == 409  # and a refusal writes nothing
    assert len(await desk.log("checklist_step_approved")) == 2


# two people at the same time


async def test_two_admins_deciding_at_once_give_one_decision(
    desk: Desk, make_client: Clients, database: Database
) -> None:
    await make_user(database, "second.boss@test.com", "admin")
    other = await signed_in(make_client, "second.boss@test.com")
    await desk.finish(0, 1)
    for index in (0, 1):
        answers = await asyncio.gather(
            desk.decide(index, "approve"),
            desk.decide(index, "reject", reason=WHY, by=other),
            desk.decide(index, "approve"),
        )
        assert sorted(a.status_code for a in answers) == [204, 409, 409]
        assert len((await desk.step(index))["reviews"]) == 1


async def test_an_approval_of_work_that_was_done_again_since_is_refused(desk: Desk) -> None:
    await desk.finish(0)
    await desk.ok(0, "reject", reason=WHY)
    await desk.finish(0)
    for refused in (await desk.decide(0, "approve", attempt=1), await desk.approve_all((0, 1))):
        assert refused.status_code == 409 and refused.json()["code"] == "review_changed"
    assert (await desk.step(0))["review_status"] == "waiting"
    await desk.ok(0, "approve", attempt=2)


async def test_finishing_the_last_steps_at_once_alerts_once(desk: Desk) -> None:
    """The engineer finishes the last step twice (a double tap): one completion, one alert."""
    team = desk.team
    await desk.finish(0, 1, 2, 3)
    url = team.url(f"/steps/{team.steps[4]}")
    assert (await team.first.post(f"{url}/complete")).status_code == 204
    file = {"name": "p.png", "content": b64(PNG)}
    assert (await team.first.post(f"{url}/evidence", json=file)).status_code == 204
    answers = await asyncio.gather(*(team.first.post(f"{url}/complete") for _ in range(3)))
    assert sorted(a.status_code for a in answers) == [204, 409, 409]
    assert len(await desk.alerts(team.admin, "checklist_ready")) == 1


async def test_no_file_is_ever_deleted_by_a_decision(desk: Desk) -> None:
    await desk.finish(0, 1)
    async with desk.team.database.sessions() as session:
        before = (await session.execute(select(func.count()).select_from(StoredFile))).scalar_one()
    await desk.ok(0, "approve")
    await desk.ok(0, "undo-approval", reason="Again")
    await desk.ok(0, "reject", reason=WHY)
    await desk.ok(1, "reject", reason=WHY)
    async with desk.team.database.sessions() as session:
        assert (await session.execute(select(func.count()).select_from(StoredFile))).scalar_one() == before
        step = await session.get_one(ChecklistStep, uuid.UUID(desk.team.steps[0]))
        assert step.attempt == 2


async def test_the_sheet_shows_the_review(desk: Desk) -> None:
    await desk.finish(0, 1)
    await desk.ok(0, "approve")
    text = (await desk.team.admin.get(desk.team.url("/export.csv"))).text.splitlines()
    assert text[0].endswith(",Review")
    assert text[1].endswith(",Approved") and text[2].endswith(",Waiting for review") and text[3].endswith(",")

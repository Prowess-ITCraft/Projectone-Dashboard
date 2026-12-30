"""The small server steps: the server name, the three evidence slots, the sub-points, skipping an optional step, and
how checklists generated before SOP version 3 get them without being regenerated."""

import base64
import copy
import json
import uuid
from typing import Any

import httpx
import pytest
from sqlalchemy import select, update

from app.db import Database
from app.models import AuditLog, ChecklistEvidence, ChecklistStep, Customer, SopStep
from tests.conftest import Clients
from tests.test_checklist import PNG, heic
from tests.test_lookups import BODY, VIEWS_BY_TITLE, Office, seed, server_definition
from tests.test_lookups import office as office

NAME_STEP = "Define server name"
SLOT_STEP = "All components initialization check (must match the order 100%)"
DRIVERS = "Drivers update, then Windows update"
SKIP_STEP = "Select features"
TEAMING = "Network teaming"
SLOTS = ["components", "raid", "rps"]


def b64(content: bytes) -> str:
    return base64.b64encode(content).decode()


class Work:
    def __init__(self, office: Office):
        self.office = office

    async def step(self, title: str) -> dict[str, Any]:
        return next(s for s in await self.office.steps() if s["title"].startswith(title))

    def url(self, step: dict[str, Any], tail: str) -> str:
        return f"/projects/{self.office.project}/checklist/steps/{step['id']}/{tail}"

    async def post(self, step: dict[str, Any], tail: str, body: Any = None, who: str = "first") -> httpx.Response:
        return await self.office.eng[who].post(self.url(step, tail), json=body)

    async def name(self, step: dict[str, Any], name: str, who: str = "first") -> httpx.Response:
        return await self.office.eng[who].put(self.url(step, "server-name"), json={"name": name})

    async def upload(
        self, step: dict[str, Any], slot: str | None = None, content: bytes = PNG, name: str = "a.png"
    ) -> httpx.Response:
        body = {"name": name, "content": b64(content)} | ({"slot": slot} if slot else {})
        return await self.post(step, "evidence", body)

    async def finish_before(self, title: str) -> dict[str, Any]:
        """Completes every step before this one, and returns it."""
        for step in await self.office.steps():
            if step["title"].startswith(title):
                break
            if step["state"] != "complete":
                await self.office.finish(step["id"])
        return await self.step(title)

    async def audit(self, action: str) -> list[AuditLog]:
        async with self.office.database.sessions() as session:
            return list((await session.execute(select(AuditLog).where(AuditLog.action == action))).scalars())


@pytest.fixture
async def work(office: Office) -> Work:
    await seed(office.database, server_definition(3))
    await office.checklist()
    return Work(office)


# the server name


async def test_a_typed_server_name_is_saved_trimmed_and_wins_over_the_suggestion(work: Work) -> None:
    step = await work.finish_before(NAME_STEP)
    assert step["settings"]["asks_server_name"] and step["settings"]["server_name_suggestion"] == "Acme Ltd Server"
    assert step["server_name"] is None
    assert (await work.post(step, "complete")).status_code == 204  # marked done, to take evidence
    assert (await work.upload(step)).status_code == 204

    for bad in ("", "   ", "x" * 101, "two\nlines", "tab\there"):
        answer = await work.name(step, bad)
        assert answer.status_code == 400 and answer.json()["code"] == "invalid_server_name", repr(bad)
    assert (await work.name(step, "  ACME-DC01  ")).status_code == 204
    assert (await work.step(NAME_STEP))["server_name"] == "ACME-DC01"
    assert (await work.name(step, "x" * 100)).status_code == 204
    assert (await work.name(step, "ACME-DC01")).status_code == 204

    assert (await work.post(step, "complete")).status_code == 204
    done = await work.step(NAME_STEP)
    assert (done["state"], done["server_name"]) == ("complete", "ACME-DC01")
    assert (await work.name(step, "Other")).status_code == 409  # read only once completed
    entries = await work.audit("server_name_saved")
    assert len(entries) == 3
    assert "ACME" not in json.dumps([e.details for e in entries])
    assert {(e.details or {})["source"] for e in entries} == {"typed"}
    assert set(entries[0].details or {}) == {"stepId", "actor", "source"}
    shown = (await work.office.admin.get(f"/projects/{work.office.project}/checklist")).json()["steps"]
    assert next(s for s in shown if s["title"] == NAME_STEP)["server_name"] == "ACME-DC01"


async def test_completing_without_saving_stores_the_suggestion_worked_out_by_the_server(work: Work) -> None:
    step = await work.finish_before(NAME_STEP)
    assert (await work.post(step, "complete")).status_code == 204
    # without evidence the completion is refused and no name is stored
    assert (await work.post(step, "complete")).json()["code"] == "evidence_required"
    assert (await work.step(NAME_STEP))["server_name"] is None and await work.audit("server_name_saved") == []
    assert (await work.upload(step)).status_code == 204
    # a name sent with the completion is ignored
    sent = {"server_name": "EVIL", "name": "EVIL"}
    assert (await work.post(step, "complete", sent)).status_code == 204
    done = await work.step(NAME_STEP)
    assert (done["state"], done["server_name"]) == ("complete", "Acme Ltd Server")
    (entry,) = await work.audit("server_name_saved")
    assert (entry.details or {})["source"] == "suggested"
    assert "Acme" not in json.dumps(entry.details)


@pytest.mark.parametrize(("customer", "suggested"), [("  ", ""), ("x" * 200, "x" * 100)])
async def test_the_suggestion_needs_a_customer_name_and_is_kept_within_the_limit(
    work: Work, database: Database, customer: str, suggested: str
) -> None:
    async with database.sessions() as session, session.begin():
        await session.execute(update(Customer).values(name=customer))
    step = await work.finish_before(NAME_STEP)
    assert step["settings"]["server_name_suggestion"] == suggested
    assert (await work.post(step, "complete")).status_code == 204
    assert (await work.upload(step)).status_code == 204
    answer = await work.post(step, "complete")
    if suggested:
        assert answer.status_code == 204 and (await work.step(NAME_STEP))["server_name"] == suggested
        return
    assert answer.status_code == 409 and "no customer name" in answer.json()["message"]
    assert (await work.step(NAME_STEP))["state"] == "awaiting_evidence"
    assert (await work.name(step, "DC01")).status_code == 204
    assert (await work.post(step, "complete")).status_code == 204


async def test_only_the_engineer_assigned_now_saves_a_name_or_skips(work: Work) -> None:
    step = await work.finish_before(NAME_STEP)
    assert (await work.name(step, "A", "never")).status_code == 404
    assert (await work.office.admin.put(work.url(step, "server-name"), json={"name": "A"})).status_code == 403
    skippable = await work.step(SKIP_STEP)
    assert (await work.post(skippable, "skip", {"reason": "x" * 20}, "never")).status_code == 404
    handover = {"from": work.office.ids["first"], "to": work.office.ids["second"]}
    base = f"/projects/{work.office.project}"
    assert (await work.office.admin.post(f"{base}/reassign", json=handover)).status_code == 200
    assert (await work.name(step, "A")).status_code == 403
    assert (await work.post(skippable, "skip", {"reason": "x" * 20})).status_code == 403
    await work.office.set_status("on_hold")
    assert (await work.name(step, "A", "second")).status_code == 409


async def test_a_name_is_taken_only_where_it_is_asked_for(work: Work) -> None:
    first = (await work.office.steps())[0]
    answer = await work.name(first, "A")
    assert answer.status_code == 409 and answer.json()["code"] == "no_server_name"
    locked = await work.step(NAME_STEP)
    assert (await work.name(locked, "A")).json()["code"] == "step_locked"


# the three slots


async def test_each_slot_needs_a_file_and_only_the_slots_of_the_step_are_taken(work: Work) -> None:
    step = await work.finish_before(SLOT_STEP)
    assert [s["key"] for s in step["settings"]["evidence_slots"]] == SLOTS
    assert (await work.post(step, "complete")).status_code == 204
    for slot in (None, "other", "RAID"):
        refused = await work.upload(step, slot)
        assert refused.status_code == 400 and refused.json()["code"] == "unknown_slot"

    assert (await work.upload(step, "components")).status_code == 204
    assert (await work.upload(step, "raid", heic(), "board.heic")).status_code == 204
    missing = await work.post(step, "complete")
    assert missing.status_code == 409 and "RPS (Redundant Power Supply)" in missing.json()["message"]
    assert "RAID" not in missing.json()["message"]
    assert (await work.upload(step, "rps")).status_code == 204
    files = (await work.step(SLOT_STEP))["evidence"]
    assert sorted(f["slot"] for f in files) == SLOTS
    converted = next(f for f in files if f["slot"] == "raid")
    assert (converted["name"], converted["media_type"]) == ("board.jpg", "image/jpeg")
    assert (await work.post(step, "complete")).status_code == 204

    plain = await work.step("BIOS and firmware update")
    assert (await work.post(plain, "complete")).status_code == 204
    assert (await work.upload(plain, "raid")).status_code == 400
    assert (await work.upload(plain)).status_code == 204


async def test_older_files_without_a_slot_do_not_count_for_one(work: Work, database: Database) -> None:
    step = await work.finish_before(SLOT_STEP)
    assert (await work.post(step, "complete")).status_code == 204
    for slot in SLOTS:
        assert (await work.upload(step, slot)).status_code == 204
    async with database.sessions() as session, session.begin():  # as uploaded before version 3
        rows = await session.execute(select(ChecklistEvidence).where(ChecklistEvidence.slot == "rps"))
        rows.scalars().one().slot = None
    files = (await work.step(SLOT_STEP))["evidence"]
    assert [f["slot"] for f in files].count(None) == 1
    refused = await work.post(step, "complete")
    assert refused.status_code == 409 and "RPS" in refused.json()["message"]
    for _ in range(5):  # the old file takes nothing from the field's five
        assert (await work.upload(step, "rps")).status_code == 204
    assert (await work.upload(step, "rps")).json()["code"] == "too_many_files"


async def test_each_field_takes_five_files_and_an_ordinary_step_five_in_all(work: Work) -> None:
    step = await work.finish_before(SLOT_STEP)
    assert (await work.post(step, "complete")).status_code == 204
    for _ in range(5):
        assert (await work.upload(step, "raid")).status_code == 204
    sixth = await work.upload(step, "raid")
    assert (
        sixth.status_code == 409 and sixth.json()["message"] == "Each evidence field can have at most 5 evidence files."
    )
    for slot in ("components", "rps"):
        for _ in range(5):
            assert (await work.upload(step, slot)).status_code == 204
    assert len((await work.step(SLOT_STEP))["evidence"]) == 15
    assert (await work.post(step, "complete")).status_code == 204

    plain = await work.step("BIOS and firmware update")
    assert (await work.post(plain, "complete")).status_code == 204
    for _ in range(5):
        assert (await work.upload(plain)).status_code == 204
    assert (await work.upload(plain)).json()["message"] == "A step can have at most 5 evidence files."


async def test_the_seed_updates_only_the_hint_of_a_stored_version_3(database: Database) -> None:
    current = server_definition(3)
    old = copy.deepcopy(current)
    old["steps"][5]["evidence_hint"] = "Three images: system / BIOS screenshot, RAID screenshot, RPS photo"
    old["steps"][5]["params"] = {"kept": True}
    assert await seed(database, old) is True

    async def stored() -> list[tuple[Any, ...]]:
        async with database.sessions() as session:
            rows = await session.execute(
                select(SopStep.id, SopStep.title, SopStep.evidence_hint, SopStep.params).order_by(SopStep.id)
            )
            return [tuple(r) for r in rows.all()]

    before = await stored()
    assert await seed(database, current) is False
    after = await stored()
    changed = [(b, a) for b, a in zip(before, after, strict=True) if a != b]
    assert len(changed) == 1
    ((was, now),) = changed
    assert now[2] == current["steps"][5]["evidence_hint"] and now[3] == {"kept": True} and now[:2] == was[:2]
    assert await seed(database, current) is False and await stored() == after
    async with database.sessions() as session:
        entries = (await session.execute(select(AuditLog).where(AuditLog.action == "sop_hints_updated"))).scalars()
        assert [(e.details or {})["steps"] for e in entries] == [1]


async def test_a_checklist_with_the_old_hint_shows_the_hint_that_names_the_fields(
    work: Work, database: Database
) -> None:
    async with database.sessions() as session, session.begin():  # as copied before the hint changed
        await session.execute(
            update(ChecklistStep).where(ChecklistStep.title == SLOT_STEP).values(evidence_hint="Three images")
        )
    step = await work.step(SLOT_STEP)
    for field in step["settings"]["evidence_slots"]:
        assert field["label"] in step["evidence_hint"]


async def test_step_10_shows_two_sub_points_and_keeps_its_title(work: Work) -> None:
    step = await work.step(DRIVERS)
    assert step["title"].endswith("(motherboard driver: network card, display driver, host controller, host storage)")
    assert step["settings"]["sub_points"] == [
        "Motherboard driver update: network card, display driver, host controller, host storage",
        "Windows update",
    ]


# skipping


async def test_an_optional_step_is_skipped_with_a_reason_and_counts_as_done(work: Work) -> None:
    step = await work.step(SKIP_STEP)
    assert step["settings"]["can_skip"]
    early = await work.post(step, "skip", {"reason": "Not needed at this site"})
    assert early.status_code == 409 and early.json()["code"] == "step_locked"
    step = await work.finish_before(SKIP_STEP)
    for reason in ("", "too short", "   short     "):
        refused = await work.post(step, "skip", {"reason": reason})
        assert refused.status_code == 400 and refused.json()["code"] == "reason_required"
    before = (await work.office.eng["first"].get("/my/projects")).json()[0]["steps_done"]
    reason = "Customer does not want these features"
    assert (await work.post(step, "skip", {"reason": f"  {reason}  "})).status_code == 204

    done = await work.step(SKIP_STEP)
    assert (done["state"], done["done"], done["progress"]) == ("complete", True, 100)
    assert done["skip_reason"] == reason and done["skipped_by_name"] == "Eng first" and done["skipped_at"]
    assert done["completed_by_name"] is None
    steps = await work.office.steps()
    after = steps[next(i for i, s in enumerate(steps) if s["id"] == step["id"]) + 1]
    assert after["locked"] is False
    assert (await work.office.eng["first"].get("/my/projects")).json()[0]["steps_done"] == before + 1
    summary = (await work.office.admin.get(f"/projects/{work.office.project}/checklists")).json()[0]
    assert summary["steps_done"] == before + 1
    admin = (await work.office.admin.get(f"/projects/{work.office.project}/checklist")).json()["steps"]
    assert next(s for s in admin if s["id"] == step["id"])["skip_reason"] == reason

    # final for the engineer
    assert (await work.post(step, "untick")).status_code == 403
    assert (await work.post(step, "complete")).status_code == 409
    assert (await work.post(step, "skip", {"reason": reason})).status_code == 409
    assert (await work.post(after, "complete")).status_code == 204

    (entry,) = await work.audit("step_skipped")
    assert entry.details is not None and entry.details["reasonLength"] == len(reason)
    assert "Customer does not" not in json.dumps([entry.details, entry.before, entry.after, entry.reason])

    # an Admin sends it back: it is open again, and the reason for skipping is kept in its history
    reject = f"/projects/{work.office.project}/checklist/steps/{step['id']}/reject"
    body = {"attempt": 1, "reason": "This is needed after all"}
    assert (await work.office.admin.post(reject, json=body)).status_code == 204
    again = await work.step(SKIP_STEP)
    assert (again["state"], again["skip_reason"], again["skipped_at"], again["progress"]) == ("pending", None, None, 0)
    assert again["reviews"][0]["skip_reason"] == reason and again["reviews"][0]["submitted_by_name"] == "Eng first"
    # it may be skipped again, with a new reason
    assert (await work.post(step, "skip", {"reason": "The customer confirmed by phone"})).status_code == 204
    assert (await work.step(SKIP_STEP))["review_status"] == "waiting"


async def test_only_an_untouched_optional_step_with_all_before_it_done_can_be_skipped(
    work: Work, database: Database
) -> None:
    reason = {"reason": "Not needed at this site"}
    step = await work.finish_before(SKIP_STEP)
    assert (await work.post(step, "complete")).status_code == 204  # started
    assert (await work.post(step, "skip", reason)).json()["code"] == "step_started"
    assert (await work.post(step, "untick")).status_code == 204

    # an earlier step that is open, although the one just before is done
    first = (await work.office.steps())[0]
    async with database.sessions() as session, session.begin():
        early = await session.get_one(ChecklistStep, uuid.UUID(first["id"]))
        early.state, early.review_status = "pending", None
    refused = await work.post(step, "skip", reason)
    assert refused.status_code == 409 and refused.json()["message"] == "Finish step 1 first."
    async with database.sessions() as session:
        row = await session.get_one(ChecklistStep, uuid.UUID(step["id"]))
        assert row.state == "pending" and row.skipped_at is None


async def test_network_teaming_is_required_now(work: Work) -> None:
    step = await work.finish_before(TEAMING)
    assert step["settings"] is None
    refused = await work.post(step, "skip", {"reason": "Not needed at this site"})
    assert refused.status_code == 409 and refused.json()["code"] == "not_skippable"


async def test_a_step_an_engineer_added_gets_none_of_this(work: Work) -> None:
    checklist = (await work.office.admin.get(f"/projects/{work.office.project}/checklists")).json()[0]["id"]
    added = await work.office.eng["first"].post(
        f"/projects/{work.office.project}/checklists/{checklist}/added-steps",
        json={"title": NAME_STEP, "reason": "Needed at this customer"},
    )
    assert added.status_code == 201
    mine = next(s for s in await work.office.steps() if s["id"] == added.json()["id"])
    assert mine["settings"] is None and mine["lookup"] is None
    assert (await work.name(mine, "A")).status_code == 409


# checklists that already exist


async def test_a_checklist_from_version_1_gets_the_new_behaviour_once_version_3_is_seeded(
    make_client: Clients, office: Office
) -> None:
    await seed(office.database, server_definition(1))
    await office.checklist()
    work = Work(office)
    assert (await work.step(NAME_STEP))["settings"] is None
    assert (await work.step(SKIP_STEP))["settings"]["can_skip"] is False  # optional, but not skippable yet
    assert (await work.post(await work.step(TEAMING), "skip", {"reason": "x" * 20})).status_code == 409
    async with office.database.sessions() as session:
        copied = sorted((await session.execute(select(ChecklistStep.id, ChecklistStep.sop_version_id))).all())

    assert await seed(office.database, server_definition(2)) is True
    assert await seed(office.database, server_definition(3)) is True
    assert await seed(office.database, server_definition(3)) is False

    assert (await work.step(NAME_STEP))["settings"]["asks_server_name"]
    assert len((await work.step(SLOT_STEP))["settings"]["evidence_slots"]) == 3
    assert (await work.step(SKIP_STEP))["settings"]["can_skip"]
    assert (await work.step(TEAMING))["settings"] is None
    assert await office.shown() == VIEWS_BY_TITLE
    assert (await office.upload(BODY)).status_code == 201
    assert await office.shown() == VIEWS_BY_TITLE
    async with office.database.sessions() as session:
        after = sorted((await session.execute(select(ChecklistStep.id, ChecklistStep.sop_version_id))).all())
    assert after == copied

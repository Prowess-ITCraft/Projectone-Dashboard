"""A server reconfiguration checklist through the API: the answers an engineer saves, the path they give, what is
hidden or blocked, the counts, who may write and who may read. Customer Acme Ltd and the answers are invented."""

import json
from typing import Any

import httpx
import pytest
from sqlalchemy import select

from app.db import Database
from app.models import AuditLog, ChecklistEvidence, ChecklistStep
from tests.test_lookups import PNG, Office, seed
from tests.test_lookups import office as office
from tests.test_reconfiguration_rules import LAST_STEPS, OS_STEP, POLICIES_STEP, reconfiguration_file, seed_module

CONDITION = "Server condition: is it unstable, with constant critical errors or visible issues?"
EVENTS = "Event Viewer: Windows logs"
BACKUP = "Data backup before format"
FORMAT = "Format (C drive) done"
CLEAN = {"total_errors": 0, "critical_errors": 0, "kernel_error": False}
SECRET_TEXT = "invented secret wording 123"


class Job:
    """One reconfiguration checklist of the office's project, and what the first engineer does on it."""

    def __init__(self, office: Office):
        self.office = office

    def url(self, step: dict[str, Any], tail: str) -> str:
        return f"/projects/{self.office.project}/checklist/steps/{step['id']}/{tail}"

    async def checklist(self) -> dict[str, Any]:
        response = await self.office.eng["first"].get(f"/projects/{self.office.project}/checklist")
        assert response.status_code == 200, response.text
        body: dict[str, Any] = response.json()
        return body

    async def steps(self) -> list[dict[str, Any]]:
        steps: list[dict[str, Any]] = (await self.checklist())["steps"]
        return steps

    async def shown(self) -> list[str]:
        return [s["title"] for s in await self.steps() if s["applies"]]

    async def step(self, key: str) -> dict[str, Any]:
        return next(s for s in await self.steps() if s["step_key"] == key or s["title"].startswith(key))

    async def path(self) -> dict[str, Any]:
        (path,) = (await self.checklist())["paths"]
        return dict(path)

    async def answer(self, key: str, who: str = "first", **answers: Any) -> httpx.Response:
        step = await self.step(key)
        return await self.office.eng[who].put(self.url(step, "answers"), json={"answers": answers})

    async def do(self, key: str, **answers: Any) -> None:
        """Answers the step if it asks anything, then finishes it with evidence."""
        step = await self.step(key)
        if step["settings"] and step["settings"]["fields"]:
            saved = await self.answer(key, **answers)
            assert saved.status_code == 204, saved.text
        await self.office.finish(step["id"])

    async def run_to_the_end(self, **by_key: dict[str, Any]) -> None:
        """Finishes every step that applies, in order, using the answers given per key."""
        while True:
            nxt = next((s for s in await self.steps() if s["applies"] and s["state"] != "complete"), None)
            if nxt is None:
                return
            await self.do(nxt["step_key"] or nxt["title"], **by_key.get(nxt["step_key"] or "", {}))


async def started(office: Office, hyper_v: bool = False) -> Job:
    await seed(office.database, seed_module().resolve_definition(reconfiguration_file()))
    base = f"/projects/{office.project}/checklists"
    body = {"module_type": "server", "work_type": "existing", "options": {"hyper_v": hyper_v}}
    made = await office.admin.post(base, json=body)
    assert made.status_code == 201, made.text
    assert (await office.admin.post(f"{base}/{made.json()['id']}/publish")).status_code == 204
    return Job(office)


async def counts(office: Office) -> tuple[int, int]:
    """The step counts the Admin's list and the engineer's list show."""
    admin = (await office.admin.get(f"/projects/{office.project}/checklists")).json()[0]
    mine = next(p for p in (await office.eng["first"].get("/my/projects")).json() if p["id"] == office.project)
    assert (admin["step_count"], admin["steps_done"]) == (mine["step_count"], mine["steps_done"])
    return int(admin["step_count"]), int(admin["steps_done"])


# the paths


async def test_an_unstable_server_goes_the_format_path_with_the_domain_steps_blocked(office: Office) -> None:
    job = await started(office, hyper_v=True)
    assert (await job.path())["recommended_start"] is None
    assert (await job.step(OS_STEP))["applies"] is False  # no format asked for yet
    before = await counts(office)

    saved = await job.answer("condition", unstable=True, what_you_see="Reboots every hour")
    assert saved.status_code == 204
    path = await job.path()
    assert (path["severity"], path["recommended_start"], path["recommended_start_label"]) == (
        "required",
        "format",
        "Format",
    )
    assert path["badges"] == ["format_required", "blocked"] and path["blocked_count"] > 10

    shown = await job.shown()
    assert shown[1:4] == [BACKUP, FORMAT, OS_STEP] and shown[-6:] == LAST_STEPS
    assert not [t for t in shown if t.startswith(("Event Viewer", "System file", "DISM", "Check Disk", "Manual fix"))]
    assert not [t for t in shown if t in ("DCDIAG", "Remove Active Directory")]
    assert "Server Manager: install the Hyper-V role" in shown and POLICIES_STEP in shown

    # the format steps are free; everything after them is blocked and refuses every write
    await job.do("condition", unstable=True, what_you_see="Reboots every hour")
    blocked = await job.step(OS_STEP)
    assert blocked["blocked_reason"] and blocked["locked"] and blocked["locked_reason"] == blocked["blocked_reason"]
    eng = office.eng["first"]
    for tail, body in (
        ("complete", None),
        ("evidence", {"name": "a.png", "content": PNG}),
        ("comments", {"body": "hello"}),
        ("untick", None),
        ("skip", {"reason": "not needed at all"}),
    ):
        refused = await eng.post(job.url(blocked, tail), json=body)
        assert refused.status_code == 409 and refused.json()["code"] == "step_blocked", tail
    polices = await job.step(POLICIES_STEP)
    assert (await eng.post(job.url(polices, "complete"))).json()["code"] == "step_blocked"
    # nothing wrote anything on the blocked step
    assert not (await job.step(OS_STEP))["evidence"] and not (await job.step(OS_STEP))["comments"]

    await job.do("backup")
    assert (await job.step(OS_STEP))["blocked_reason"]  # the backup alone is not enough
    await job.do("format")
    after = await job.step(OS_STEP)
    assert after["blocked_reason"] is None and after["locked"] is False
    assert (await job.path())["badges"] == ["format_required"]
    total, done = await counts(office)
    assert done == 3 and total == len(await job.shown())
    assert before[0] < total  # the format path has more steps than the first look

    await job.run_to_the_end()
    total, done = await counts(office)
    assert total == done == len(await job.shown())
    steps = await job.steps()
    assert all(s["state"] == "complete" for s in steps if s["applies"])
    assert all(s["state"] == "pending" for s in steps if not s["applies"])


async def test_a_failed_manual_fix_also_requires_a_format_and_repairs_that_fix_everything_do_not(
    office: Office,
) -> None:
    job = await started(office)
    await job.do("condition", unstable=False)
    await job.do(
        "event_viewer", total_errors=40, critical_errors=3, kernel_error=False, ignored_errors="driver notices"
    )
    assert "System file check: sfc /scannow" in await job.shown()
    await job.do("sfc", fixed=False)
    await job.do("dism", fixed=False)
    await job.do("chkdsk", fixed=False)
    assert "Manual fix of the remaining errors" in await job.shown() and (await job.path())["severity"] is None
    await job.do("manual_fix", frequent_errors="disk", other_errors="", fixed=False, ignored_errors="")
    path = await job.path()
    assert (path["severity"], path["recommended_start"]) == ("required", "format")
    assert BACKUP in await job.shown() and "Domain controller health in Event Viewer" not in await job.shown()
    assert (await job.step(POLICIES_STEP))["blocked_reason"]


async def test_repairs_that_fix_everything_and_a_kernel_error_only_recommend(office: Office) -> None:
    job = await started(office)
    await job.do("condition", unstable=False)
    await job.do("event_viewer", total_errors=12, critical_errors=1, kernel_error=True, ignored_errors="")
    path = await job.path()
    assert (path["severity"], path["recommended_start"], path["badges"]) == (
        "recommended",
        "format",
        ["format_recommended"],
    )
    await job.do("sfc", fixed=True)
    shown = await job.shown()
    assert "DISM online repair" not in shown and BACKUP not in shown
    assert (await job.step("Domain controller health"))["blocked_reason"] is None  # the engineer may carry on
    await job.do("dc_health", errors_found=False)
    path = await job.path()
    assert (path["severity"], path["badges"]) == ("recommended", ["format_recommended"])
    assert not (await job.step(POLICIES_STEP))["locked"] or (await job.step(POLICIES_STEP))["locked_reason"] is None


async def test_the_domain_path_with_and_without_an_ad_rebuild_and_policies_only(office: Office) -> None:
    job = await started(office)
    await job.do("condition", unstable=False)
    await job.do("event_viewer", **CLEAN, ignored_errors="")
    assert not [t for t in await job.shown() if t.startswith(("System file", "DISM"))]
    await job.do("dc_health", errors_found=True, description="Replication warnings")
    assert "DCDIAG" in await job.shown() and "Remove Active Directory" not in await job.shown()
    # DCDIAG says resolved: straight to the policies
    await job.answer("dcdiag", errors="x", resolution="fixed it", resolved=True)
    assert (await job.path())["recommended_start"] == "policies"
    assert "Remove Active Directory" not in await job.shown() and "Promote to AD/DC" not in await job.shown()
    # not resolved: remove AD, rebuild (steps 14-16, 18-24), the data steps (25-29), then 30
    await job.answer("dcdiag", errors="x", resolution="", resolved=False)
    path = await job.path()
    assert (path["recommended_start"], path["recommended_start_label"]) == ("domain", "Domain")
    await job.do("dcdiag", errors="x", resolution="", resolved=False)
    shown = await job.shown()
    assert shown[shown.index("Remove Active Directory") :][1:4] == [
        "Server Manager: install the AD/DC role",
        "Server Manager: install the DNS role",
        "Server Manager: install the DHCP role",
    ]
    assert shown[-1] == POLICIES_STEP and "Create departments and users" in shown
    assert not {OS_STEP, BACKUP, *LAST_STEPS} & set(shown)
    assert not [t for t in shown if t.startswith("Hyper-V")]
    assert (await job.path())["blocked_count"] == 0
    await job.run_to_the_end()
    total, done = await counts(office)
    assert total == done


async def test_policies_only_is_step_30_alone_after_the_checks(office: Office) -> None:
    job = await started(office)
    await job.do("condition", unstable=False)
    await job.do("event_viewer", **CLEAN, ignored_errors="")
    await job.do("dc_health", errors_found=False, description="")
    path = await job.path()
    assert (path["recommended_start"], path["recommended_start_label"]) == ("policies", "Policies only")
    left = [s["title"] for s in await job.steps() if s["applies"] and s["state"] != "complete"]
    assert left == [POLICIES_STEP]
    await job.do(POLICIES_STEP)
    total, done = await counts(office)
    assert total == done == 4


# answers


async def test_answers_are_validated_audited_without_text_and_fixed_once_the_step_is_complete(office: Office) -> None:
    job = await started(office)
    eng = office.eng["first"]
    step = await job.step("condition")
    url = job.url(step, "answers")
    for body in (
        {"answers": {"unstable": "yes"}},
        {"answers": {"nothing_like_it": 1}},
        {"answers": {"what_you_see": 5}},
        {"answers": {"what_you_see": "x" * 2001}},
    ):
        refused = await eng.put(url, json=body)
        assert refused.status_code == 400 and refused.json()["code"] == "invalid_answer", body
    assert (await eng.put(url, json={"answers": {"unstable": True}})).status_code == 204  # saving may be partial
    assert (await job.step("condition"))["answers"] == {"unstable": True}
    # finishing needs every required answer, then the evidence
    assert (await eng.post(job.url(step, "complete"))).status_code == 204  # marked done, awaiting evidence
    again = await eng.post(job.url(step, "complete"))
    assert again.status_code == 409 and again.json()["code"] == "answers_required"
    assert "What you see" in again.json()["message"]
    assert (await job.answer("condition", unstable=True, what_you_see=SECRET_TEXT)).status_code == 204
    assert (await eng.post(job.url(step, "complete"))).json()["code"] == "evidence_required"
    upload = {"name": "a.png", "content": PNG}
    assert (await eng.post(job.url(step, "evidence"), json=upload)).status_code == 204
    assert (await eng.post(job.url(step, "complete"))).status_code == 204

    fixed = await job.answer("condition", unstable=False)
    assert fixed.status_code == 409 and fixed.json()["code"] == "step_complete"
    assert (await job.step("condition"))["answers"] == {"unstable": True, "what_you_see": SECRET_TEXT}
    # a step that asks nothing takes no answers
    nothing = await job.step(BACKUP)
    assert (await eng.put(job.url(nothing, "answers"), json={"answers": {}})).json()["code"] in (
        "no_questions",
        "step_blocked",
    )

    async with office.database.sessions() as session:
        entries = list(
            (await session.execute(select(AuditLog).where(AuditLog.action == "checklist_answers_saved"))).scalars()
        )
    assert len(entries) == 2
    assert SECRET_TEXT not in json.dumps([e.details for e in entries]) and "Reboots" not in json.dumps(
        [e.details for e in entries]
    )
    assert entries[-1].details and entries[-1].details["fields"] == ["unstable", "what_you_see"]
    assert entries[-1].details["actor"] and entries[-1].actor_id is not None


async def test_sending_a_step_back_reopens_its_answers_and_keeps_the_evidence_on_later_steps(office: Office) -> None:
    job = await started(office)
    await job.do("condition", unstable=False)
    await job.do("event_viewer", **CLEAN, ignored_errors="")
    await job.do("dc_health", errors_found=False)
    event_viewer = await job.step("event_viewer")
    health = await job.step("dc_health")
    assert len(health["evidence"]) == 1
    body = {"attempt": 1, "reason": "Count the errors again"}
    assert (await office.admin.post(job.url(event_viewer, "reject"), json=body)).status_code == 204
    reopened = await job.step("event_viewer")
    assert reopened["state"] == "pending" and reopened["answers"] == CLEAN
    assert len((await job.step("dc_health"))["evidence"]) == 1  # later evidence stays
    assert (await job.answer("event_viewer", total_errors=5, critical_errors=0, kernel_error=False)).status_code == 204
    assert "System file check: sfc /scannow" in await job.shown()  # the path follows the new answer
    assert (await job.step("event_viewer"))["reviews"][0]["answers"] == CLEAN  # what was answered before is kept
    # an engineer cannot reset, and an Admin cannot answer for them
    assert (
        await office.eng["first"].post(f"/projects/{office.project}/checklist/steps/{event_viewer['id']}/reset")
    ).status_code == 403
    admin_try = await office.admin.put(job.url(event_viewer, "answers"), json={"answers": {"total_errors": 1}})
    assert admin_try.status_code == 403


# who may read and write


async def test_handover_keeps_the_answers_and_a_past_engineer_reads_only(office: Office) -> None:
    job = await started(office)
    await job.do("condition", unstable=True, what_you_see="Reboots every hour")
    await job.answer("backup")  # a step that asks nothing: refused, not stored
    first, second, never = office.eng["first"], office.eng["second"], office.eng["never"]
    url = f"/projects/{office.project}/checklist"
    # an engineer who was never assigned sees nothing
    assert (await never.get(url)).status_code == 404
    assert (await never.put(job.url(await job.step("condition"), "answers"), json={"answers": {}})).status_code == 404

    handed = await office.admin.post(
        f"/projects/{office.project}/reassign", json={"from": office.ids["first"], "to": office.ids["second"]}
    )
    assert handed.status_code == 200, handed.text
    for client in (first, second):  # the new engineer sees what was answered; the past one still reads it
        body = (await client.get(url)).json()
        step = next(s for s in body["steps"] if s["step_key"] == "condition")
        assert (
            step["answers"] == {"unstable": True, "what_you_see": "Reboots every hour"} and step["state"] == "complete"
        )
        assert body["paths"][0]["severity"] == "required"
    backup = await job.step("backup")
    past = await first.put(job.url(backup, "answers"), json={"answers": {}})
    assert past.status_code == 403
    assert (await first.post(job.url(backup, "complete"))).status_code == 403
    assert (await second.post(job.url(backup, "complete"))).status_code == 204  # the current engineer carries on


async def test_a_project_that_is_not_in_progress_refuses_answers(office: Office) -> None:
    job = await started(office)
    step = await job.step("condition")
    await office.set_status("on_hold")
    refused = await office.eng["first"].put(job.url(step, "answers"), json={"answers": {"unstable": False}})
    assert refused.status_code == 409 and refused.json()["code"] == "project_locked"
    assert (await job.step("condition"))["answers"] == {}


async def test_hidden_steps_are_left_out_of_the_csv_and_refuse_writes(office: Office) -> None:
    job = await started(office)
    await job.do("condition", unstable=False)
    hidden = await job.step("sfc")
    assert hidden["applies"] is False
    eng = office.eng["first"]
    refused = await eng.post(job.url(hidden, "complete"))
    assert refused.status_code == 409 and refused.json()["code"] == "step_hidden"
    assert (await eng.put(job.url(hidden, "answers"), json={"answers": {"fixed": True}})).json()[
        "code"
    ] == "step_hidden"
    sheet = (await office.admin.get(f"/projects/{office.project}/checklist/export.csv")).text
    assert "System file check" not in sheet and "Event Viewer" in sheet
    rows = sheet.strip().splitlines()[1:]
    assert len(rows) == (await counts(office))[0]
    # a hidden step never holds up the next one: the next applicable step is not locked
    assert not (await job.step("event_viewer"))["locked"]


async def test_a_checklist_of_another_set_is_not_changed(office: Office, database: Database) -> None:
    """The columns are new for every checklist; one without path rules keeps every step and the old locks."""
    from tests.test_lookups import server_definition

    await seed(database, server_definition(5))
    await office.checklist()
    steps = await office.steps()
    assert len(steps) == 35 and all(s["applies"] and s["blocked_reason"] is None for s in steps)
    assert all(s["answers"] == {} and s["step_key"] is None for s in steps)
    assert (await office.eng["first"].get(f"/projects/{office.project}/checklist")).json()["paths"] == []
    assert steps[1]["locked"] and not steps[0]["locked"]
    async with database.sessions() as session:
        stored = (await session.execute(select(ChecklistStep.applies))).scalars().all()
        assert all(stored) and (await session.execute(select(ChecklistEvidence))).first() is None


@pytest.mark.parametrize("hyper_v", [False, True])
async def test_hyper_v_steps_come_only_with_the_choice_and_only_on_the_format_path(
    office: Office, hyper_v: bool
) -> None:
    job = await started(office, hyper_v=hyper_v)
    titles = [s["title"] for s in await job.steps()]
    assert ("Hyper-V: create a new VM" in titles) is hyper_v
    await job.answer("condition", unstable=True, what_you_see="x")
    shown = await job.shown()
    assert ("Hyper-V: create a new VM" in shown) is hyper_v


# review


async def _review(job: Job, key: str, decision: str, **body: Any) -> None:
    step = await job.step(key)
    done = await job.office.admin.post(job.url(step, decision), json={"attempt": step["attempt"], **body})
    assert done.status_code == 204, done.text


async def test_a_backup_sent_back_locks_the_format_until_it_is_done_again_and_approved(office: Office) -> None:
    job = await started(office)
    await job.do("condition", unstable=True, what_you_see="Reboots")
    await job.do("backup")
    assert (await job.step("format"))["locked"] is False  # nobody waits for the first review
    await _review(job, "backup", "reject", reason="The backup is not complete")

    eng = office.eng["first"]
    for wait in ("sent back", "done again"):
        blocked = await job.step("format")
        assert blocked["locked"] and "backup was sent back" in blocked["blocked_reason"], wait
        refused = await eng.post(job.url(blocked, "complete"))
        assert refused.status_code == 409 and refused.json()["code"] == "step_blocked", wait
        if wait == "sent back":
            await job.do("backup")
    assert (await job.step("backup"))["review_status"] == "waiting"

    await _review(job, "backup", "approve")
    assert (await job.step("format"))["blocked_reason"] is None
    await _review(job, "backup", "undo-approval", reason="I looked at the wrong file")
    assert (await job.step("format"))["locked"]  # not approved again
    await _review(job, "backup", "approve")
    await job.do("format")


async def test_after_the_format_a_backup_sent_back_locks_only_the_steps_that_erase_data(office: Office) -> None:
    job = await started(office)
    await job.do("condition", unstable=True, what_you_see="Reboots")
    await job.do("backup")
    await job.do("format")
    await _review(job, "backup", "reject", reason="The backup is not complete")
    assert (await job.step("format"))["state"] == "complete"  # finished work stays
    assert "backup was sent back" in (await job.step(OS_STEP))["blocked_reason"]
    blocked = [s["title"] for s in await job.steps() if s["applies"] and s["blocked_reason"]]
    assert blocked == [OS_STEP]


async def test_any_other_step_sent_back_blocks_nothing(office: Office) -> None:
    job = await started(office)
    await job.do("condition", unstable=True, what_you_see="Reboots")
    await job.do("backup")
    await job.do("format")
    await _review(job, "format", "reject", reason="The photo is not readable")
    assert (await job.step(OS_STEP))["locked"] is False
    await job.do(OS_STEP)
    await job.do("format")  # redone after a later step was finished

"""SOP version 5 of the server set: the new wording, and how checklists copied under the old titles follow it."""

from typing import Any

from sqlalchemy import func, select

from app.models import ChecklistStep, SopStep, SopVersion
from app.services.sop import _by_title
from tests.test_lookups import VIEWS_BY_TITLE, Office, seed, server_definition
from tests.test_lookups import office as office
from tests.test_server_steps import SLOT_STEP, SLOTS, Work

OLD_DRIVERS = (
    "Drivers update, then Windows update (motherboard driver: network card, display driver, host controller, "
    "host storage)"
)
OLD_FEATURES = "Select features (Network load balancing, Windows Backup, Windows file services; RDP if required)"
DRIVER_POINTS = [
    "Motherboard driver update: network card, display driver, host controller, host storage",
    "Windows update",
]
FEATURE_POINTS = [
    "Network load balancing",
    "Windows Backup",
    "Windows file services",
    "RDP, only if the customer requires it",
]


async def started(office: Office, version: int = 1) -> Work:
    await seed(office.database, server_definition(version))
    await office.checklist()
    return Work(office)


async def upgrade(office: Office) -> None:
    assert await seed(office.database, server_definition(5)) is True


def test_version_5_changes_only_the_named_steps() -> None:
    old, new = server_definition(4)["steps"], server_definition(5)["steps"]
    assert len(old) == len(new) == 41
    changed = {a["title"]: b["title"] for a, b in zip(old, new, strict=True) if a != b}
    assert changed == {
        SLOT_STEP: SLOT_STEP,
        OLD_DRIVERS: "Drivers update",
        "Server Manager: install the AD DS role": "Server Manager: install the AD/DC role",
        "Server Manager: install the Hyper-V role (Add roles and features)": "Server Manager: install the Hyper-V role",
        OLD_FEATURES: "Select features",
    }
    by_title = {s["title"]: s for s in new}
    assert by_title["Server Manager: install the Hyper-V role"]["params"] == {"when": {"option": "hyper_v"}}
    assert [s["key"] for s in by_title[SLOT_STEP]["params"]["slots"]] == SLOTS
    assert [s["label"] for s in by_title[SLOT_STEP]["params"]["slots"]] == [
        "Components initialization check",
        "RAID",
        "RPS (Redundant Power Supply)",
    ]


async def test_seeding_version_5_twice_changes_nothing_else(office: Office) -> None:
    work = await started(office, 4)

    async def snapshot() -> tuple[Any, ...]:
        async with office.database.sessions() as session:
            copied = await session.execute(
                select(ChecklistStep.title, ChecklistStep.evidence_hint).order_by(ChecklistStep.id)
            )
            old = await session.execute(
                select(SopStep.title, SopStep.params, SopStep.evidence_hint)
                .join(SopVersion)
                .where(SopVersion.version == 4)
                .order_by(SopStep.id)
            )
            return copied.all(), old.all()

    before = await snapshot()
    await upgrade(office)
    assert await seed(office.database, server_definition(5)) is False
    assert await snapshot() == before
    assert await office.count(SopVersion) == 2
    async with office.database.sessions() as session:
        assert (await session.execute(select(func.count()).select_from(SopStep))).scalar_one() == 82
    assert (await work.step("Drivers update"))["title"] == OLD_DRIVERS  # copied titles stay


async def test_a_version_1_checklist_gets_the_new_parts_through_the_old_titles(office: Office) -> None:
    work = await started(office)
    assert (await work.step("Select features"))["settings"]["optional"] is True
    await upgrade(office)
    drivers, features = await work.step("Drivers update"), await work.step("Select features")
    assert (drivers["title"], features["title"]) == (OLD_DRIVERS, OLD_FEATURES)
    assert drivers["settings"]["sub_points"] == DRIVER_POINTS
    assert features["settings"]["sub_points"] == FEATURE_POINTS
    assert (features["settings"]["optional"], features["settings"]["can_skip"]) == (False, False)


async def test_select_features_can_no_longer_be_skipped(office: Office) -> None:
    work = await started(office)
    await upgrade(office)
    step = await work.finish_before("Select features")
    refused = await work.post(step, "skip", {"reason": "The customer does not need these"})
    assert refused.status_code == 409, refused.text
    assert (await work.step("Select features"))["state"] == "pending"


async def test_step_6_keeps_uploaded_evidence_in_its_fields(office: Office) -> None:
    work = await started(office, 4)
    step = await work.finish_before(SLOT_STEP)
    assert (await work.post(step, "complete")).status_code == 204
    for slot in SLOTS:
        assert (await work.upload(step, slot)).status_code == 204
    await upgrade(office)
    step = await work.step(SLOT_STEP)
    assert [e["slot"] for e in step["evidence"]] == SLOTS
    assert [s["key"] for s in step["settings"]["evidence_slots"]] == SLOTS
    assert step["settings"]["evidence_slots"][0]["label"] == "Components initialization check"
    assert "Components initialization check; RAID" in step["evidence_hint"]
    assert (await work.post(step, "complete")).status_code == 204


async def test_lookups_and_the_server_name_still_resolve(office: Office) -> None:
    await started(office)
    await upgrade(office)
    assert await office.shown() == VIEWS_BY_TITLE
    named = next(s for s in await office.steps() if s["title"] == "Define server name")
    assert named["settings"]["asks_server_name"] is True
    assert named["settings"]["server_name_suggestion"] == "Acme Ltd Server"


async def test_a_new_checklist_has_the_new_titles(office: Office) -> None:
    await upgrade(office)
    await office.checklist()
    steps = await office.steps()
    titles = [s["title"] for s in steps]
    assert len(titles) == 35
    assert {"Drivers update", "Select features", "Server Manager: install the AD/DC role"} <= set(titles)
    drivers = next(s for s in steps if s["title"] == "Drivers update")
    assert drivers["settings"]["sub_points"] == DRIVER_POINTS
    assert not any(s["settings"] and s["settings"]["can_skip"] for s in steps)


def test_a_title_wins_over_another_steps_alias() -> None:
    found = _by_title([("Old name", {}, ""), ("New name", {"title_aliases": [" OLD NAME ", "Older"]}, "hint")])
    assert set(found) == {"new name", "older"}

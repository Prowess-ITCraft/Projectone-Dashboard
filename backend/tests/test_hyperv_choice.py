"""Server SOP version 4 and the Admin's "Hyper-V needed?" choice: which steps a draft gets, what is stored and audited,
checklists made before version 4, and the suggestion read from the PI."""

import uuid
from typing import Any

import pytest
from sqlalchemy import func, select

from app.db import Database
from app.domain import draft_options
from app.models import AuditLog, ProjectChecklist, ProjectRecord, SopSet, SopStep, SopVersion
from tests.test_lookups import VIEWS_BY_TITLE, Office, seed, server_definition
from tests.test_lookups import office as office

ROLES = [f"Server Manager: install the {r} role" for r in ("AD DS", "DNS", "DHCP")]
HV_ROLE = "Server Manager: install the Hyper-V role (Add roles and features)"
HV_STEPS = [
    "Hyper-V: open Hyper-V Manager",
    "Hyper-V: create a new VM",
    "Hyper-V: define the hardware",
    "Hyper-V: mount the OS",
    "Hyper-V: begin the installation",
]
OLD_ROLES = "Server Manager: define roles and features"


def base(office: Office, tail: str = "") -> str:
    return f"/projects/{office.project}/checklists{tail}"


async def generate(office: Office, options: Any = None, module_type: str = "server") -> Any:
    body: dict[str, Any] = {"module_type": module_type, "work_type": "new"}
    if options is not None:
        body["options"] = options
    return await office.admin.post(base(office), json=body)


async def drafted(office: Office) -> list[dict[str, Any]]:
    response = await office.admin.get(f"/projects/{office.project}/checklist")
    steps: list[dict[str, Any]] = response.json()["steps"]
    return steps


async def seed_all_versions(database: Database) -> None:
    for version in (1, 2, 3, 4):
        assert await seed(database, server_definition(version)) is True


async def put_document(office: Office, kind: str, titles: list[str], **extra: Any) -> None:
    """A document and its lines, written where the frontend's data layer writes them (the record store)."""
    project, document = uuid.UUID(office.project), str(uuid.uuid4())
    scope = extra.pop("scope", [])
    archived = extra.pop("archived", False)
    async with office.database.sessions() as session, session.begin():
        data = {"id": document, "type": kind, "active": True, "pendingDuplicate": False} | extra
        session.add(ProjectRecord(store="documents", id=document, project_id=project, data=data))
        for number, title in enumerate(titles, start=1):
            line = str(uuid.uuid4())
            data = {"id": line, "documentId": document, "no": number, "title": title, "scopeItems": scope}
            session.add(ProjectRecord(store="lines", id=line, project_id=project, data=data | {"archived": archived}))


async def choices(office: Office, module_type: str = "server") -> list[dict[str, Any]]:
    response = await office.admin.get(
        base(office, "/draft-options"), params={"module_type": module_type, "work_type": "new"}
    )
    assert response.status_code == 200, response.text
    found: list[dict[str, Any]] = response.json()["options"]
    return found


# the seed


async def test_version_4_is_added_over_1_to_3_once_and_leaves_them_alone(database: Database) -> None:
    await seed_all_versions(database)
    assert await seed(database, server_definition(4)) is False
    async with database.sessions() as session:
        server = (await session.execute(select(SopSet).where(SopSet.module_type == "server"))).scalar_one()
        rows = await session.execute(
            select(SopVersion.version, SopVersion.status, func.count(SopStep.id))
            .join(SopStep, SopStep.version_id == SopVersion.id)
            .where(SopVersion.sop_set_id == server.id)
            .group_by(SopVersion.id)
            .order_by(SopVersion.version)
        )
        assert [tuple(r) for r in rows.all()] == [(v, "published", 33) for v in (1, 2, 3)] + [(4, "published", 41)]


def test_version_4_keeps_every_other_step_of_version_3_with_its_params() -> None:
    old = [s for s in server_definition(3)["steps"] if not s["title"].startswith(OLD_ROLES)]
    added = {*ROLES, HV_ROLE, *HV_STEPS}
    assert [s for s in server_definition(4)["steps"] if s["title"] not in added] == old


# generating


@pytest.mark.parametrize("options", [None, {}, {"hyper_v": False}])
async def test_without_hyper_v_the_draft_has_35_steps(office: Office, options: Any) -> None:
    await seed_all_versions(office.database)
    made = await generate(office, options)
    assert made.status_code == 201 and made.json()["steps"] == 35, made.text
    steps = await drafted(office)
    titles = [s["title"] for s in steps]
    assert len(titles) == 35 and titles[13:16] == ROLES
    assert not any("Hyper-V:" in t or t == HV_ROLE for t in titles)
    assert all(s["evidence_required"] for s in steps if s["title"] in ROLES)
    assert [s["position"] for s in steps] == list(range(1, 11)) + list(range(1, 26))
    assert (await office.admin.get(base(office))).json()[0]["options"] == {"hyper_v": False}


async def test_with_hyper_v_the_draft_has_41_steps_in_place(office: Office) -> None:
    await seed_all_versions(office.database)
    made = await generate(office, {"hyper_v": True})
    assert made.status_code == 201 and made.json()["steps"] == 41, made.text
    steps = await drafted(office)
    titles = [s["title"] for s in steps]
    assert titles[13:17] == [*ROLES, HV_ROLE]
    after = titles.index("Group policies creation: fine-tune user policies") + 1
    assert titles[after : after + 5] == HV_STEPS and titles[after + 5] == "Network teaming"
    added = [s for s in steps if s["title"] in {*ROLES, HV_ROLE, *HV_STEPS}]
    assert len(added) == 9
    assert all(s["evidence_required"] and s["evidence_hint"] and s["phase"] == "configuration" for s in added)
    assert (await office.admin.get(base(office))).json()[0]["options"] == {"hyper_v": True}


async def test_the_audit_entry_records_the_options(office: Office) -> None:
    await seed_all_versions(office.database)
    assert (await generate(office, {"hyper_v": True})).status_code == 201
    async with office.database.sessions() as session:
        entry = (await session.execute(select(AuditLog).where(AuditLog.action == "checklist_generated"))).scalar_one()
    details = entry.details or {}
    assert details["options"] == {"hyper_v": True} and details["steps"] == 41


@pytest.mark.parametrize("options", [{"hyperv": True}, {"hyper_v": True, "other": False}, {"hyper_v": "yes"}, []])
async def test_unknown_or_badly_typed_options_are_refused(office: Office, options: Any) -> None:
    await seed_all_versions(office.database)
    assert (await generate(office, options)).status_code == 422
    assert await office.count(ProjectChecklist) == 0


async def test_only_an_admin_generates_or_reads_the_choices(office: Office) -> None:
    await seed_all_versions(office.database)
    body = {"module_type": "server", "work_type": "new", "options": {"hyper_v": True}}
    for who in ("first", "second"):
        made = await office.eng[who].post(base(office), json=body)
        read = await office.eng[who].get(base(office, "/draft-options"), params={"work_type": "new"})
        expected = 403 if who == "first" else 404  # an unassigned engineer does not learn the project exists
        assert (made.status_code, read.status_code) == (expected, expected)
    assert await office.count(ProjectChecklist) == 0


async def test_discarding_and_generating_again_changes_the_choice(office: Office) -> None:
    await seed_all_versions(office.database)
    first = (await generate(office, {"hyper_v": True})).json()["id"]
    assert (await generate(office, {"hyper_v": False})).json()["code"] == "checklist_exists"
    assert (await office.admin.delete(base(office, f"/{first}"))).status_code == 204
    assert (await generate(office, {"hyper_v": False})).json()["steps"] == 35
    assert len(await drafted(office)) == 35
    assert (await office.admin.get(base(office))).json()[0]["options"] == {"hyper_v": False}


async def test_a_set_without_conditions_asks_nothing_and_stores_no_options(office: Office) -> None:
    definition = server_definition(3) | {"key": "general", "module_type": None}
    await seed(office.database, definition)
    assert await choices(office, "firewall") == []
    assert (await generate(office, {"hyper_v": True}, "firewall")).json()["steps"] == 33
    assert (await office.admin.get(base(office))).json()[0]["options"] == {}


async def test_a_published_version_3_checklist_is_untouched_and_still_resolves_by_title(office: Office) -> None:
    await seed(office.database, server_definition(3))
    await office.checklist()
    before = await office.steps()
    await seed(office.database, server_definition(4))
    after = await office.steps()
    assert after == before and len(after) == 33
    assert await office.shown() == VIEWS_BY_TITLE
    by_title = {s["title"]: s["settings"] for s in after}
    assert len(by_title["All components initialization check (must match the order 100%)"]["evidence_slots"]) == 3
    assert by_title["Define server name"]["asks_server_name"] is True
    assert next(s for s in after if s["title"].startswith("Select features"))["settings"]["can_skip"] is True


async def test_a_version_4_checklist_resolves_the_same_by_title(office: Office) -> None:
    await seed_all_versions(office.database)
    await office.checklist()
    assert await office.shown() == VIEWS_BY_TITLE


# the suggestion


@pytest.mark.parametrize(
    ("text", "word"),
    [
        ("Setup of 2 VM on the server", "VM"),
        ("Two vms, configured", "VMs"),
        ("Licence (VM).", "VM"),
        ("Hyper-V setup", "Hyper-V"),
        ("hyper v role", "Hyper-V"),
        ("HYPERV", "Hyper-V"),
        ("VMware vSphere", None),
        ("DVM writer", None),
        ("Hyper-converged storage", None),
        ("", None),
    ],
)
def test_the_words_that_suggest_hyper_v(text: str, word: str | None) -> None:
    assert draft_options.hyper_v_word([text]) == word


async def test_a_pi_line_suggests_yes_and_the_admin_may_still_say_no(office: Office) -> None:
    await seed_all_versions(office.database)
    await put_document(office, "pi", ["Rack server", "Windows Server with 2 VMs"])
    assert await choices(office) == [{"key": "hyper_v", "suggested": True, "matched": "VMs"}]
    assert (await generate(office, {"hyper_v": False})).json()["steps"] == 35


async def test_a_scope_bullet_of_a_pi_line_counts(office: Office) -> None:
    await seed_all_versions(office.database)
    await put_document(office, "pi", ["Server setup"], scope=["Hyper-V configuration"])
    assert (await choices(office))[0]["matched"] == "Hyper-V"


@pytest.mark.parametrize(
    ("kind", "title", "extra"),
    [
        ("po", "Server with VM", {}),
        ("pi", "VMware licence for a DVM", {}),
        ("pi", "Server with VM", {"active": False}),
        ("pi", "Server with VM", {"pendingDuplicate": True}),
        ("pi", "Server with VM", {"archived": True}),
    ],
)
async def test_nothing_else_suggests_it(office: Office, kind: str, title: str, extra: dict[str, Any]) -> None:
    await seed_all_versions(office.database)
    await put_document(office, kind, [title], **extra)
    assert await choices(office) == [{"key": "hyper_v", "suggested": False, "matched": None}]

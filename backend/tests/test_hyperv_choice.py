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
NOT_SUGGESTED = {"key": "hyper_v", "suggested": False, "matched": None, "source": None, "more": 0}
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


async def put_document(office: Office, kind: str, titles: list[str], **extra: Any) -> list[str]:
    """A document and its lines, written where the frontend's data layer writes them (the record store). Returns the
    ids of the lines."""
    project, document = uuid.UUID(office.project), str(uuid.uuid4())
    scope = extra.pop("scope", [])
    archived = extra.pop("archived", False)
    module_type = extra.pop("module_type", "server")
    ids = [str(uuid.uuid4()) for _ in titles]
    async with office.database.sessions() as session, session.begin():
        data = {"id": document, "type": kind, "active": True, "pendingDuplicate": False} | extra
        session.add(ProjectRecord(store="documents", id=document, project_id=project, data=data))
        for number, (line, title) in enumerate(zip(ids, titles, strict=True), start=1):
            data = {"id": line, "documentId": document, "no": number, "title": title, "scopeItems": scope}
            data |= {"moduleType": module_type, "archived": archived}
            session.add(ProjectRecord(store="lines", id=line, project_id=project, data=data))
    return ids


async def put_module(office: Office, product: str, services: list[str], paired: list[str]) -> str:
    """A server module of customer XXXXXX's project, as confirming the classification saves it."""
    module = str(uuid.uuid4())
    data: dict[str, Any] = {"id": module, "moduleType": "server", "productLineId": product}
    data |= {"serviceLineIds": services, "pairedLineIds": paired}
    async with office.database.sessions() as session, session.begin():
        session.add(ProjectRecord(store="modules", id=module, project_id=uuid.UUID(office.project), data=data))
    return module


async def choices(office: Office, module_type: str = "server", module_ref: str | None = None) -> list[dict[str, Any]]:
    params = {"module_type": module_type, "work_type": "new"}
    if module_ref:
        params["module_ref"] = module_ref
    response = await office.admin.get(base(office, "/draft-options"), params=params)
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
    assert [m.word for m in draft_options.hyper_v_matches([(1, [text])])] == ([word] if word else [])


@pytest.mark.parametrize(
    "text",
    [
        "VM " + "x " * 100,
        "x " * 100 + "VM",
        "x " * 50 + "includes 2 VM for XXXXXX " + "y " * 50,
    ],
)
def test_a_long_text_is_cut_to_a_short_snippet_around_the_word(text: str) -> None:
    snippet = draft_options.hyper_v_matches([(1, [text])])[0].snippet
    assert len(snippet) <= 60 and "VM" in snippet and "..." in snippet


async def test_a_pi_line_suggests_yes_and_the_admin_may_still_say_no(office: Office) -> None:
    await seed_all_versions(office.database)
    await put_document(office, "pi", ["Rack server", "Windows Server with 2 VMs"])
    source = {"line": 2, "word": "VMs", "snippet": "Windows Server with 2 VMs"}
    assert await choices(office) == [
        {"key": "hyper_v", "suggested": True, "matched": "VMs", "source": source, "more": 0}
    ]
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
    assert await choices(office) == [NOT_SUGGESTED]


async def test_a_hosted_service_of_another_module_does_not_suggest_it_for_the_server(office: Office) -> None:
    await seed_all_versions(office.database)
    [server] = await put_document(office, "pi", ["Rack server for XXXXXX"])
    await put_document(office, "pi", ["Disaster recovery through hosted VM Server"], module_type="hosted_dr")
    module = await put_module(office, server, [], [])
    assert await choices(office, module_ref=module) == [NOT_SUGGESTED]
    assert await choices(office) == [NOT_SUGGESTED]


@pytest.mark.parametrize("joined_as", ["paired", "service"])
@pytest.mark.parametrize(
    ("title", "word"), [("Licence for 2 VMs", "VMs"), ("Setup of Hyper-V virtual machines", "Hyper-V")]
)
async def test_a_line_joined_to_the_server_suggests_it_and_is_named(
    office: Office, joined_as: str, title: str, word: str
) -> None:
    await seed_all_versions(office.database)
    server, joined = await put_document(office, "pi", ["Rack server for XXXXXX", title])
    paired, services = ([joined], []) if joined_as == "paired" else ([], [joined])
    module = await put_module(office, server, services, paired)
    source = {"line": 2, "word": word, "snippet": title}
    assert await choices(office, module_ref=module) == [
        {"key": "hyper_v", "suggested": True, "matched": word, "source": source, "more": 0}
    ]


async def test_a_scope_bullet_of_the_server_line_is_read(office: Office) -> None:
    await seed_all_versions(office.database)
    [server] = await put_document(office, "pi", ["Rack server"], scope=["Create 2 VMs for XXXXXX"])
    found = await choices(office, module_ref=await put_module(office, server, [], []))
    assert found[0]["source"] == {"line": 1, "word": "VMs", "snippet": "Create 2 VMs for XXXXXX"}


async def test_a_server_line_that_belongs_to_another_server_is_not_read(office: Office) -> None:
    await seed_all_versions(office.database)
    first, second = await put_document(office, "pi", ["Rack server", "Tower server with 2 VMs"])
    assert await choices(office, module_ref=await put_module(office, first, [], [])) == [NOT_SUGGESTED]
    assert (await choices(office, module_ref=await put_module(office, second, [], [])))[0]["suggested"] is True


async def test_a_line_that_needs_no_checklist_is_ignored(office: Office) -> None:
    await seed_all_versions(office.database)
    [server] = await put_document(office, "pi", ["Rack server"])
    [other] = await put_document(office, "pi", ["Battery bank for the VM host"], module_type="none")
    module = await put_module(office, server, [other], [])
    assert await choices(office, module_ref=module) == [NOT_SUGGESTED]


async def test_the_first_of_two_matching_lines_is_named_and_the_other_counted(office: Office) -> None:
    await seed_all_versions(office.database)
    server, licence, setup = await put_document(
        office, "pi", ["Rack server", "Licence for 2 VMs", "Hyper-V setup for XXXXXX"]
    )
    module = await put_module(office, server, [setup], [licence])
    found = (await choices(office, module_ref=module))[0]
    assert found["source"] == {"line": 2, "word": "VMs", "snippet": "Licence for 2 VMs"}
    assert found["more"] == 1

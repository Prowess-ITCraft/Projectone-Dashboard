"""The table of draft options (draft_options.OPTIONS): the firewall and NAS options found in the words of a module's PI
lines, a phrase wrapped over two printed lines, the choice stored with the draft, and the steps a draft gets. The SOP
sets here are test-only fixtures with invented step titles (no firewall or NAS SOP ships yet); the project is customer
XXXXXX's and every line is invented."""

import uuid
from typing import Any

import pytest

from app.domain import draft_options
from app.models import ProjectRecord
from tests.test_lookups import Office, seed
from tests.test_lookups import office as office

OPTION_KEYS = {
    "firewall": ["security", "vpn", "multi_isp", "email_block", "bandwidth", "policies"],
    "nas": ["data_migration", "backup_jobs", "remote_access", "user_access", "secured_access"],
}


def fixture_set(module_type: str, keys: list[str]) -> dict[str, Any]:
    """A tiny SOP set for tests: one step always, and one step for each option."""
    steps: list[dict[str, Any]] = [{"phase": "installation", "title": "Always step", "evidence_required": False}]
    for key in keys:
        step = {"phase": "configuration", "title": f"Step for {key}", "evidence_required": False}
        steps.append(step | {"params": {"when": {"option": key}}})
    # a firewall's set is named after its brand: the modules of these tests are Sophos
    set_type = "firewall-sophos" if module_type == "firewall" else module_type
    return {"key": f"test-{set_type}", "name": f"Test {set_type}", "module_type": set_type} | {
        "work_type": "new",
        "version": 1,
        "steps": steps,
    }


def matched(key: str, *texts: str) -> list[str]:
    option = next(o for o in draft_options.OPTIONS if o.key == key)
    return [m.word for m in option.matches([(1, list(texts))])]


@pytest.mark.parametrize(
    ("key", "texts"),
    [
        ("security", ["Defining Content Filtering Policies"]),
        ("security", ["Unwanted sites blocking"]),
        ("security", ["Web filter for staff"]),
        ("security", ["Blocking social sites"]),
        ("vpn", ["SSL VPN Configuration for remote users"]),
        ("vpn", ["Site to site tunnel"]),
        ("vpn", ["Access for work from home users"]),
        ("multi_isp", ["Multiple ISP Configuration & load balancing"]),
        ("multi_isp", ["Multi-WAN failover"]),
        ("email_block", ["Public Email domain blocking"]),
        ("bandwidth", ["Internet Bandwidth allocation for all users"]),
        ("policies", ["Defining & punching policies for network security"]),
        ("data_migration", ["one time Data migration, porting"]),
        ("backup_jobs", ["individual file/folder backup schedule and security controls"]),
        ("backup_jobs", ["Back up schedule for each user"]),
        ("remote_access", ["Remote access configuration"]),
        ("user_access", ["Add/remove user file access"]),
        ("secured_access", ["Secured access setup"]),
    ],
)
def test_the_words_of_each_option_are_found(key: str, texts: list[str]) -> None:
    assert matched(key, *texts)


@pytest.mark.parametrize(
    ("key", "texts"),
    [
        ("security", ["Network Firewall Configuration"]),
        ("vpn", ["Provide a service for home"]),
        ("bandwidth", ["Allocation of users"]),
        ("data_migration", ["Setup and installation"]),
        ("remote_access", ["Remote desktop"]),
    ],
)
def test_other_words_do_not_suggest_an_option(key: str, texts: list[str]) -> None:
    assert matched(key, *texts) == []


@pytest.mark.parametrize(
    ("key", "first", "second"),
    [
        ("vpn", "Configuration of the SSL", "VPN for remote users"),
        ("multi_isp", "Multiple", "ISP configuration"),
        ("multi_isp", "Load", "balancing of two links"),
        ("email_block", "Public email", "domain blocking"),
        ("policies", "Defining &", "punching policies"),
        ("backup_jobs", "Individual file/folder back", "up schedule"),
        ("secured_access", "Secured", "access setup"),
    ],
)
def test_a_phrase_wrapped_over_two_printed_lines_is_found(key: str, first: str, second: str) -> None:
    assert matched(key, "Setup charges:", first, second)
    assert matched(key, "Setup charges:", f"{first} {second}") == matched(key, "Setup charges:", first, second)


def test_the_word_and_snippet_come_from_the_joined_text() -> None:
    option = next(o for o in draft_options.OPTIONS if o.key == "vpn")
    (found,) = option.matches([(4, ["Setup", "Configure SSL", "VPN for staff"])])
    assert (found.line, found.word) == (4, "SSL VPN")
    assert "SSL VPN" in found.snippet


def test_the_table_keys_are_unique_and_each_option_names_the_module_types_it_is_for() -> None:
    keys = [o.key for o in draft_options.OPTIONS]
    assert len(keys) == len(set(keys))
    for module_type, wanted in OPTION_KEYS.items():
        assert [o.key for o in draft_options.OPTIONS if o.module_types == (module_type,)] == wanted
    assert draft_options.OPTIONS[0].key == draft_options.HYPER_V and draft_options.OPTIONS[0].module_types is None


async def add_module(office: Office, module_type: str, lines: list[tuple[str, list[str]]]) -> str:
    """A module with its PI lines (title and bullets), written as confirming the classification saves them."""
    project, document, module = uuid.UUID(office.project), str(uuid.uuid4()), str(uuid.uuid4())
    ids = [str(uuid.uuid4()) for _ in lines]
    async with office.database.sessions() as session, session.begin():
        data = {"id": document, "type": "pi", "active": True, "pendingDuplicate": False}
        session.add(ProjectRecord(store="documents", id=document, project_id=project, data=data))
        for number, (line, (title, scope)) in enumerate(zip(ids, lines, strict=True), start=1):
            data = {"id": line, "documentId": document, "no": number, "title": title, "scopeItems": scope}
            data |= {"moduleType": module_type, "archived": False}
            session.add(ProjectRecord(store="lines", id=line, project_id=project, data=data))
        data = {"id": module, "moduleType": module_type, "productLineId": ids[0], "serviceLineIds": ids[1:]}
        session.add(ProjectRecord(store="modules", id=module, project_id=project, data=data))
    return module


async def ask(office: Office, module_type: str, module: str) -> list[dict[str, Any]]:
    params = {"module_type": module_type, "module_ref": module, "work_type": "new"}
    response = await office.admin.get(f"/projects/{office.project}/checklists/draft-options", params=params)
    assert response.status_code == 200, response.text
    found: list[dict[str, Any]] = response.json()["options"]
    return found


FIREWALL_SETUP = (
    "Sophos One Time Setup Installation Configuration Charges:",
    ["Network Firewall Configuration", "SSL", "VPN Configuration for remote users", "Internet Bandwidth allocation"],
)


async def test_the_draft_screen_gets_each_detected_option_with_its_reason(office: Office) -> None:
    await seed(office.database, fixture_set("firewall", OPTION_KEYS["firewall"]))
    module = await add_module(office, "firewall", [("Sophos XGS 100 appliance", []), FIREWALL_SETUP])
    options = await ask(office, "firewall", module)
    assert [o["key"] for o in options] == OPTION_KEYS["firewall"]
    by_key = {o["key"]: o for o in options}
    assert [k for k, o in by_key.items() if o["suggested"]] == ["vpn", "bandwidth"]
    assert by_key["vpn"]["matched"] == "SSL VPN" and by_key["vpn"]["source"]["line"] == 2
    assert by_key["vpn"]["label"] == "VPN needed?"
    assert by_key["security"] == {
        "key": "security",
        "suggested": False,
        "matched": None,
        "source": None,
        "more": 0,
        "label": "Security (content filtering, blocking sites) needed?",
    }


async def test_only_the_options_the_sop_asks_for_and_the_module_type_allows_are_offered(office: Office) -> None:
    await seed(office.database, fixture_set("firewall", ["vpn", "remote_access", "hyper_v"]))
    module = await add_module(office, "firewall", [("Sophos XGS 100 appliance", []), FIREWALL_SETUP])
    # remote_access is a NAS option, so a firewall is never asked it; hyper_v applies to any module type
    assert [o["key"] for o in await ask(office, "firewall", module)] == ["hyper_v", "vpn"]
    await seed(office.database, fixture_set("nas", ["remote_access", "vpn"]))
    nas = await add_module(office, "nas", [("16TB QNAP storage", []), ("QNAP Setup", ["Remote access configuration"])])
    options = await ask(office, "nas", nas)
    assert [(o["key"], o["suggested"]) for o in options] == [("remote_access", True)]


async def test_a_draft_gets_a_step_only_for_the_options_chosen_and_stores_the_choice(office: Office) -> None:
    await seed(office.database, fixture_set("firewall", OPTION_KEYS["firewall"]))
    module = await add_module(office, "firewall", [("Sophos XGS 100 appliance", []), FIREWALL_SETUP])
    body = {
        "module_ref": module,
        "module_type": "firewall",
        "work_type": "new",
        "options": {"vpn": True, "security": False},
    }
    made = await office.admin.post(f"/projects/{office.project}/checklists", json=body)
    assert made.status_code == 201, made.text
    assert made.json()["steps"] == 2  # the step that is always there, and the one for vpn
    listed = (await office.admin.get(f"/projects/{office.project}/checklists")).json()[0]
    assert listed["options"] == dict.fromkeys(OPTION_KEYS["firewall"], False) | {"vpn": True}
    assert listed["option_labels"]["vpn"] == "VPN needed?" and "hyper_v" not in listed["option_labels"]
    steps = (await office.admin.get(f"/projects/{office.project}/checklist")).json()["steps"]
    assert sorted(s["title"] for s in steps) == ["Always step", "Step for vpn"]


@pytest.mark.parametrize("options", [{"vpn": "yes"}, {"nothing": True}, {"vpn": 1}, {"vpn": None}])
async def test_an_unknown_option_or_a_value_that_is_not_true_or_false_is_refused(office: Office, options: Any) -> None:
    body = {"module_type": "firewall", "work_type": "new", "options": options}
    assert (await office.admin.post(f"/projects/{office.project}/checklists", json=body)).status_code == 422

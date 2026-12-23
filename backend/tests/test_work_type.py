"""New installation or existing setup, per module (ADR 0012): the suggestion from the module's own PI lines, the
Admin's choice, the refusal when there are no steps for an existing setup, and the one work type per project. The
line wording is what such orders use; the project is customer XXXXXX's and every record is invented."""

import uuid
from typing import Any

import pytest
from sqlalchemy import func, select

from app.domain import work_type
from app.models import ProjectChecklist, ProjectRecord
from tests.test_hyperv_choice import put_document
from tests.test_lookups import Office, seed, server_definition
from tests.test_lookups import office as office
from tests.test_reconfiguration_rules import reconfiguration_file, seed_module

SERVER_AD = (
    "Server AD Re-configuration: Windows Setup Installation, Configuration along with Domain Setup, User creation, "
    "User Profile configuration, Group Policy defining And one year tech support maintenance charges"
)
EDR = "Acronis EDR - Extended Detection and Response per annum, Workloads: Servers, VMs, Workstations, Hosting Servers"
FIREWALL = "Sophos One Time Setup Installation Configuration Charges: Network Firewall Configuration"


@pytest.mark.parametrize("word", work_type.EXISTING_SETUP_WORDS)
def test_every_word_of_the_list_suggests_an_existing_setup(word: str) -> None:
    (match,) = work_type.existing_setup_matches([(3, [f"XXXXXX {word.upper()} charges"])])
    assert (match.line, match.word) == (3, word.upper())


@pytest.mark.parametrize("text", ["XXXXXX upgrade", "preexisting fault", "reinstalled", "migrations", "new setup"])
def test_only_whole_words_of_the_list_count(text: str) -> None:
    assert work_type.existing_setup_matches([(1, [text])]) == []


NAS_SETUP = (
    "QNAP Setup, Installation, Configuration, one time Data migration, porting & One year support charges",
    "Server files/folders migration, remote access configuration",
)


def test_migration_is_new_work_for_a_nas_and_still_an_existing_setup_for_other_modules() -> None:
    lines = [(2, list(NAS_SETUP))]
    assert work_type.existing_setup_matches(lines, "nas") == []
    for module_type in ("server", "firewall", None):
        (match,) = work_type.existing_setup_matches(lines, module_type)
        assert (match.line, match.word) == (2, "migration")
    # the other words still count for a NAS
    (match,) = work_type.existing_setup_matches([(1, ["XXXXXX NAS reconfiguration"])], "nas")
    assert match.word == "reconfiguration"


def test_one_word_for_the_whole_project() -> None:
    assert work_type.overall([]) is None
    assert work_type.overall(["new", "new"]) == "new"
    assert work_type.overall(["existing"]) == "existing"
    assert work_type.overall(["existing", "new"]) == "mixed"


async def add_module(office: Office, module_type: str, titles: list[str]) -> str:
    """One module with its PI lines, as confirming the classification saves them; returns the module's id."""
    ids = await put_document(office, "pi", titles, module_type=module_type)
    module = str(uuid.uuid4())
    data = {"id": module, "moduleType": module_type, "productLineId": ids[0], "serviceLineIds": ids[1:]}
    async with office.database.sessions() as session, session.begin():
        session.add(ProjectRecord(store="modules", id=module, project_id=uuid.UUID(office.project), data=data))
    return module


async def seed_sets(office: Office) -> None:
    for version in (1, 2, 3, 4, 5):
        await seed(office.database, server_definition(version))
    await seed(office.database, seed_module().resolve_definition(reconfiguration_file()))
    general = seed_module()
    await seed(office.database, general.load_definition(general.DEFINITIONS / "sop_general_installation.json"))
    await seed(office.database, general.load_definition(general.DEFINITIONS / "sop_firewall_sophos_new.json"))


async def ask(office: Office, module_type: str, module: str, work: str | None = None) -> dict[str, Any]:
    params = {"module_type": module_type, "module_ref": module} | ({"work_type": work} if work else {})
    response = await office.admin.get(f"/projects/{office.project}/checklists/draft-options", params=params)
    assert response.status_code == 200, response.text
    body: dict[str, Any] = response.json()
    return body


async def generate(office: Office, module_type: str, module: str, work: str) -> Any:
    body = {"module_type": module_type, "module_ref": module, "work_type": work}
    return await office.admin.post(f"/projects/{office.project}/checklists", json=body)


async def work_types_of(office: Office) -> dict[str, str | None]:
    response = await office.admin.get("/work-types")
    assert response.status_code == 200, response.text
    return {row["project_id"]: row["work_type"] for row in response.json()}


async def mixed(office: Office) -> tuple[str, str, str]:
    await seed_sets(office)
    server = await add_module(office, "server", [SERVER_AD, "XXXXXX migration of mailboxes"])
    eps = await add_module(office, "eps", [EDR])
    firewall = await add_module(office, "firewall", [FIREWALL])
    return server, eps, firewall


async def test_each_module_gets_its_own_suggestion_with_the_line_that_says_it(office: Office) -> None:
    server, eps, firewall = await mixed(office)
    answer = await ask(office, "server", server)
    assert (answer["work_type"], answer["available"]) == ("existing", True)
    suggestion = answer["suggestion"]
    assert (suggestion["work_type"], suggestion["more"]) == ("existing", 1)
    assert (suggestion["source"]["line"], suggestion["source"]["word"]) == (1, "Re-configuration")
    assert "Re-configuration" in suggestion["source"]["snippet"]
    for module_type, module in (("eps", eps), ("firewall", firewall)):
        other = await ask(office, module_type, module)
        assert other["suggestion"] == {"work_type": "new", "source": None, "more": 0}
        assert (other["work_type"], other["available"]) == ("new", True)


async def test_the_admin_can_choose_the_other_work_type(office: Office) -> None:
    server, _, _ = await mixed(office)
    answer = await ask(office, "server", server, "new")
    assert (answer["work_type"], answer["suggestion"]["work_type"]) == ("new", "existing")
    assert (await generate(office, "server", server, "new")).status_code == 201
    assert (await office.admin.get(f"/projects/{office.project}/checklists")).json()[0]["work_type"] == "new"


async def test_no_existing_setup_steps_means_nothing_is_generated(office: Office) -> None:
    _, _, firewall = await mixed(office)
    answer = await ask(office, "firewall", firewall, "existing")
    assert (answer["available"], answer["options"]) == (False, [])
    refused = await generate(office, "firewall", firewall, "existing")
    assert refused.status_code == 404
    assert refused.json()["code"] == "reconfiguration_not_available"
    assert refused.json()["message"] == "Reconfiguration steps for this module are not available yet"
    async with office.database.sessions() as session:
        assert await session.scalar(select(func.count()).select_from(ProjectChecklist)) == 0


async def test_the_project_work_type_is_mixed_new_or_existing_and_the_choice_wins(office: Office) -> None:
    project = office.project
    assert (await work_types_of(office)).get(project) is None
    server, _, _ = await mixed(office)
    assert (await work_types_of(office))[project] == "mixed"
    assert (await generate(office, "server", server, "new")).status_code == 201
    assert (await work_types_of(office))[project] == "new"


async def test_a_project_of_only_one_kind_says_so(office: Office) -> None:
    await seed_sets(office)
    await add_module(office, "server", [SERVER_AD])
    assert (await work_types_of(office))[office.project] == "existing"


async def test_an_engineer_cannot_read_the_work_types(office: Office) -> None:
    assert (await office.eng["first"].get("/work-types")).status_code == 403


async def test_a_nas_whose_lines_speak_of_data_migration_is_new_work(office: Office) -> None:
    await seed_sets(office)
    nas = await add_module(office, "nas", ["16TB Redundant QNAP Auto Data Backup Storage Solution", *NAS_SETUP])
    answer = await ask(office, "nas", nas)
    assert answer["suggestion"] == {"work_type": "new", "source": None, "more": 0}
    assert answer["work_type"] == "new"
    assert (await work_types_of(office))[office.project] == "new"
    server = await add_module(office, "server", [SERVER_AD, "XXXXXX migration of mailboxes"])
    assert (await ask(office, "server", server))["suggestion"]["work_type"] == "existing"

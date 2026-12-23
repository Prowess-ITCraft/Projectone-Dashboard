"""Which PI lines decide the suggested work type and the detected options: support-only lines decide neither, the
standard "one time data migration" wording never says existing, and options read the setup lines only. Customer
XXXXXX's, every name and model invented."""

from typing import Any

import pytest

from app.domain import work_type
from tests.test_draft_option_table import OPTION_KEYS, add_module, ask, fixture_set
from tests.test_lookups import Office, seed
from tests.test_lookups import office as office

SUPPORT = (
    "XXXXXX One Year Support Charges for VPN Firewall Includes:",
    ["Add/Delete accounts", "Firmware patching", "Monthly reporting", "Redefining controls for existing users"],
)
SETUP = ("XXXXXX One Time Setup Installation Configuration Charges:", ["Network Firewall Configuration"])
SPEC = [
    "VPN Throughput 1 Gbps",
    "Web URL Filter",
    "VPN, BM & Load Balancing & Failover",
    "Active-Active, Active-Passive, Clustering",
]
STANDARD = "one time Data migration, porting"


async def suggestion(office: Office, module_type: str, module: str) -> dict[str, Any]:
    params = {"module_type": module_type, "module_ref": module}
    response = await office.admin.get(f"/projects/{office.project}/checklists/draft-options", params=params)
    assert response.status_code == 200, response.text
    found: dict[str, Any] = response.json()["suggestion"]
    return found


async def project_type(office: Office) -> str | None:
    response = await office.admin.get("/work-types")
    found: dict[str, str | None] = {row["project_id"]: row["work_type"] for row in response.json()}
    return found[office.project]


async def test_a_support_line_with_existing_users_wording_leaves_a_firewall_new(office: Office) -> None:
    module = await add_module(office, "firewall", [("XXXXXX FW-100 appliance", SPEC), SETUP, SUPPORT])
    assert (await suggestion(office, "firewall", module))["work_type"] == "new"
    assert await project_type(office) == "new"


async def test_a_real_setup_line_with_existing_wording_still_suggests_existing(office: Office) -> None:
    setup = (SETUP[0], ["Reconfiguration of the existing firewall"])
    module = await add_module(office, "firewall", [("XXXXXX FW-100 appliance", []), setup, SUPPORT])
    assert (await suggestion(office, "firewall", module))["work_type"] == "existing"
    assert await project_type(office) == "existing"


@pytest.mark.parametrize("module_type", ["backup", "cloud_backup", "nas"])
@pytest.mark.parametrize("wording", [STANDARD, "one time data migration", "One Time Data Migration"])
async def test_one_time_data_migration_keeps_a_module_new(office: Office, module_type: str, wording: str) -> None:
    line = ("XXXXXX Setup Installation Configuration Charges:", [f"{wording} & policies"])
    module = await add_module(office, module_type, [("XXXXXX product line", []), line])
    assert (await suggestion(office, module_type, module))["work_type"] == "new"
    assert await project_type(office) == "new"


def test_standard_wording_is_not_existing_for_any_module_but_other_migration_is() -> None:
    for module_type in ("backup", "cloud_backup", "nas", "server", "firewall", None):
        assert work_type.existing_setup_matches([(1, [STANDARD, "one time data migration"])], module_type) == []
    for module_type in ("server", "firewall", None):
        found = work_type.existing_setup_matches([(1, [f"{STANDARD}", "XXXXXX server migration"])], module_type)
        assert [m.word for m in found] == ["migration"]
    assert [m.word for m in work_type.existing_setup_matches([(1, ["XXXXXX we migrate mail"])], "server")] == []


async def test_a_line_with_server_migration_still_suggests_existing_for_a_server(office: Office) -> None:
    line = ("XXXXXX Setup Installation Charges:", [STANDARD, "XXXXXX server migration"])
    module = await add_module(office, "server", [("XXXXXX SRV-9 server", []), line])
    assert (await suggestion(office, "server", module))["work_type"] == "existing"


async def test_a_hardware_only_firewall_order_detects_no_options(office: Office) -> None:
    await seed(office.database, fixture_set("firewall", OPTION_KEYS["firewall"]))
    module = await add_module(office, "firewall", [("XXXXXX Sophos FW-100 appliance", SPEC), SUPPORT])
    options = await ask(office, "firewall", module)
    assert options and not [o["key"] for o in options if o["suggested"]]


async def test_options_come_from_the_setup_line_only(office: Office) -> None:
    await seed(office.database, fixture_set("firewall", OPTION_KEYS["firewall"]))
    setup = (SETUP[0], ["Network Firewall Configuration", "Internet Bandwidth allocation"])
    module = await add_module(office, "firewall", [("XXXXXX Sophos FW-100 appliance", SPEC), setup, SUPPORT])
    options = await ask(office, "firewall", module)
    assert [o["key"] for o in options if o["suggested"]] == ["bandwidth"]

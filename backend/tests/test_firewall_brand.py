"""Which checklist a firewall gets: the list of its brand (FortiGate or Sophos), read from the module's main product
line first and then its paired lines; no checklist for a brand that is not one of these; NAS has its own list. The sets
are the shipped step lists; the project is customer XXXXXX's and every line and model name is invented."""

import json
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import func, select

from app.domain import firewall_brand
from app.models import ProjectChecklist
from tests.conftest import BACKEND
from tests.test_draft_option_table import add_module
from tests.test_lookups import Office, seed
from tests.test_lookups import office as office

Line = tuple[str, list[str]]
DEFINITIONS = Path(BACKEND) / "scripts" / "data"
FORTIGATE: Line = ("FortiGate FG-XQ40 appliance with 1 year protection", [])
FORTIGATE_SETUP = (
    "Fortinet One Time Setup Installation Configuration Charges:",
    ["Network Firewall Configuration", "SSL VPN Configuration for remote users"],
)
FORTIGATE_SUPPORT: Line = ("Fortinet One Year Support Charges", [])
SOPHOS: Line = ("Sophos XGS-77 appliance with 3 years Xtreme Protection", [])
SOPHOS_SETUP = (
    "Sophos One Time Setup Installation Configuration Charges:",
    ["Network Firewall Configuration", "SSL VPN Configuration for remote users"],
)
SOPHOS_SUPPORT: Line = ("Sophos One Year Support Charges for VPN Firewall", [])
UNKNOWN: Line = ("Zentrix ZX-9 firewall appliance", [])
UNKNOWN_SETUP = ("Zentrix One Time Setup Installation Configuration Charges:", ["Network Firewall Configuration"])
NAS_LINES = [
    ("QNAP TS-XQ44 4-bay NAS with 16TB storage", []),
    ("QNAP One Time Setup Installation Configuration Charges:", ["Files and folders migration"]),
]
FILES = {
    "firewall-fortigate": ("sop_firewall_fortigate_new.json", 21),
    "firewall-sophos": ("sop_firewall_sophos_new.json", 22),
    "nas": ("sop_nas_new.json", 15),
}


@pytest.mark.parametrize(
    ("text", "brand"),
    [
        ("FortiGate FG-XQ40", "fortigate"),
        ("Fortinet One Time Setup", "fortigate"),
        ("FortiWiFi FWF-XQ1", "fortigate"),
        ("FortiGuard unified protection", "fortigate"),
        ("Sophos One Year Support", "sophos"),
        ("XGS 100 appliance", "sophos"),
        ("XGS-88", "sophos"),
        ("XG 135 rev 3", "sophos"),
        ("XGS100", "sophos"),
        ("Zentrix ZX-9 firewall", None),
        ("xgsomething enclosure", None),  # "xg" at the start of another word is not the Sophos model
        ("Sophos and Fortinet comparison", None),  # both brands: the line cannot decide
        ("", None),
    ],
)
def test_the_brand_words_of_a_line(text: str, brand: str | None) -> None:
    assert firewall_brand.brand_in(text) == brand


def test_the_main_line_decides_first_then_the_paired_lines_in_order() -> None:
    assert firewall_brand.brand_of(["Sophos XGS 77", "Fortinet One Time Setup"]) == "sophos"
    assert firewall_brand.brand_of(["Firewall 8 port", "Fortinet One Time Setup", "Sophos support"]) == "fortigate"
    assert firewall_brand.brand_of(["Sophos and Fortinet box", "Sophos support"]) == "sophos"
    assert firewall_brand.brand_of(["Zentrix firewall", "Zentrix setup"]) is None
    assert firewall_brand.brand_of([]) is None
    assert firewall_brand.set_type("sophos") == "firewall-sophos" and firewall_brand.set_type(None) is None


async def seed_all(office: Office) -> None:
    for name in (
        "sop_general_installation.json",
        "sop_firewall_fortigate_new.json",
        "sop_firewall_sophos_new.json",
        "sop_nas_new.json",
    ):
        await seed(office.database, json.loads((DEFINITIONS / name).read_text(encoding="utf-8")))


async def options_of(office: Office, module_type: str, module: str | None, work: str = "new") -> dict[str, Any]:
    params = {"module_type": module_type, "work_type": work} | ({"module_ref": module} if module else {})
    response = await office.admin.get(f"/projects/{office.project}/checklists/draft-options", params=params)
    assert response.status_code == 200, response.text
    body: dict[str, Any] = response.json()
    return body


async def generate(
    office: Office, module_type: str, module: str | None, work: str = "new", vpn: bool | None = None
) -> Any:
    body: dict[str, Any] = {"module_type": module_type, "work_type": work}
    body |= {"module_ref": module} if module else {}
    body |= {"options": {"vpn": vpn}} if vpn is not None else {}
    return await office.admin.post(f"/projects/{office.project}/checklists", json=body)


async def titles_of(office: Office, module: str) -> list[str]:
    steps = (await office.admin.get(f"/projects/{office.project}/checklist")).json()["steps"]
    return [s["title"] for s in steps if s["module_ref"] == module]


def file_titles(module_type: str, *, vpn: bool = True) -> list[str]:
    """The step titles of a set; without `vpn`, those that ask for the VPN answer Yes are left out."""
    name, _ = FILES[module_type]
    definition = json.loads((DEFINITIONS / name).read_text(encoding="utf-8"))
    return [s["title"] for s in definition["steps"] if vpn or s.get("params", {}).get("when") != {"option": "vpn"}]


@pytest.mark.parametrize(
    ("lines", "set_type"),
    [
        ([FORTIGATE, FORTIGATE_SETUP, FORTIGATE_SUPPORT], "firewall-fortigate"),
        ([SOPHOS, SOPHOS_SETUP, SOPHOS_SUPPORT], "firewall-sophos"),
    ],
)
async def test_a_firewall_gets_the_list_of_its_brand(
    office: Office, lines: list[tuple[str, list[str]]], set_type: str
) -> None:
    await seed_all(office)
    module = await add_module(office, "firewall", lines)
    answer = await options_of(office, "firewall", module)
    assert (answer["available"], answer["unavailable"]) == (True, None)
    assert [(o["key"], o["label"], o["suggested"]) for o in answer["options"]] == [("vpn", "VPN needed?", True)]
    made = await generate(office, "firewall", module, vpn=True)
    assert made.status_code == 201, made.text
    assert made.json()["steps"] == FILES[set_type][1]
    assert sorted(await titles_of(office, module)) == sorted(file_titles(set_type))
    async with office.database.sessions() as session:
        row = (await session.execute(select(ProjectChecklist))).scalar_one()
        assert (row.module_type, row.module_ref) == ("firewall", module)


async def test_a_hardware_only_firewall_order_still_gets_a_list_and_is_asked_about_vpn(office: Office) -> None:
    await seed_all(office)
    module = await add_module(office, "firewall", [FORTIGATE])
    (vpn,) = (await options_of(office, "firewall", module))["options"]
    assert (vpn["key"], vpn["suggested"]) == ("vpn", False)  # nothing in a hardware line says VPN was ordered
    assert (await generate(office, "firewall", module, vpn=False)).json()["steps"] == 18
    other = await add_module(office, "firewall", [FORTIGATE])
    assert (await generate(office, "firewall", other, vpn=True)).json()["steps"] == 21  # the Admin can still say Yes
    steps = (await office.admin.get(f"/projects/{office.project}/checklist")).json()["steps"]
    assert len(steps) == 39 and {s["state"] for s in steps} == {"pending"}


@pytest.mark.parametrize(
    ("lines", "set_type", "with_vpn", "without_vpn"),
    [
        ([FORTIGATE, FORTIGATE_SETUP, FORTIGATE_SUPPORT], "firewall-fortigate", 21, 18),
        ([SOPHOS, SOPHOS_SETUP, SOPHOS_SUPPORT], "firewall-sophos", 22, 17),
    ],
)
async def test_the_vpn_answer_adds_or_leaves_out_the_vpn_steps(
    office: Office, lines: list[Line], set_type: str, with_vpn: int, without_vpn: int
) -> None:
    await seed_all(office)
    yes = await add_module(office, "firewall", lines)
    no = await add_module(office, "firewall", lines)
    assert (await generate(office, "firewall", yes, vpn=True)).json()["steps"] == with_vpn
    assert (await generate(office, "firewall", no, vpn=False)).json()["steps"] == without_vpn
    assert sorted(await titles_of(office, yes)) == sorted(file_titles(set_type))
    assert sorted(await titles_of(office, no)) == sorted(file_titles(set_type, vpn=False))
    assert not [t for t in await titles_of(office, no) if "VPN" in t]
    listed = {
        c["module_ref"]: c["options"] for c in (await office.admin.get(f"/projects/{office.project}/checklists")).json()
    }
    assert (listed[yes], listed[no]) == ({"vpn": True}, {"vpn": False})


async def test_a_nas_gets_its_own_list(office: Office) -> None:
    await seed_all(office)
    module = await add_module(office, "nas", NAS_LINES)
    answer = await options_of(office, "nas", module)
    assert (answer["available"], answer["unavailable"], answer["options"]) == (True, None, [])
    assert (await generate(office, "nas", module)).json()["steps"] == 15
    assert sorted(await titles_of(office, module)) == sorted(file_titles("nas"))


async def test_the_brand_is_read_from_the_main_line_first_and_then_the_paired_lines(office: Office) -> None:
    await seed_all(office)
    main_first = await add_module(office, "firewall", [SOPHOS, FORTIGATE_SETUP])
    assert (await generate(office, "firewall", main_first, vpn=True)).json()["steps"] == 22
    paired = await add_module(office, "firewall", [("Firewall 8 port 1U appliance", []), FORTIGATE_SETUP])
    assert (await generate(office, "firewall", paired, vpn=True)).json()["steps"] == 21


async def test_a_brand_that_is_not_known_gets_no_checklist_and_no_general_one(office: Office) -> None:
    await seed_all(office)  # the general set is there, and a firewall must not fall back to it
    module = await add_module(office, "firewall", [UNKNOWN, UNKNOWN_SETUP])
    answer = await options_of(office, "firewall", module)
    assert (answer["available"], answer["unavailable"], answer["options"]) == (False, "brand", [])
    refused = await generate(office, "firewall", module)
    assert refused.status_code == 404
    assert refused.json()["code"] == "checklist_brand_not_available"
    assert refused.json()["message"] == "Checklist steps for this brand are not available yet"
    async with office.database.sessions() as session:
        assert (await session.execute(select(func.count()).select_from(ProjectChecklist))).scalar_one() == 0


async def test_a_firewall_with_no_module_cannot_be_told_and_gets_no_checklist(office: Office) -> None:
    await seed_all(office)
    assert (await options_of(office, "firewall", None))["unavailable"] == "brand"
    assert (await generate(office, "firewall", None)).json()["code"] == "checklist_brand_not_available"


async def test_a_known_brand_with_no_published_set_gets_no_checklist(office: Office) -> None:
    await seed(office.database, json.loads((DEFINITIONS / "sop_general_installation.json").read_text(encoding="utf-8")))
    module = await add_module(office, "firewall", [SOPHOS, SOPHOS_SETUP])
    assert (await options_of(office, "firewall", module))["unavailable"] == "brand"
    assert (await generate(office, "firewall", module)).status_code == 404


async def test_two_firewalls_of_different_brands_each_get_their_own_list(office: Office) -> None:
    await seed_all(office)
    sophos = await add_module(office, "firewall", [SOPHOS, SOPHOS_SETUP])
    forti = await add_module(office, "firewall", [FORTIGATE, FORTIGATE_SETUP, FORTIGATE_SUPPORT])
    assert (await generate(office, "firewall", sophos, vpn=True)).json()["steps"] == 22
    assert (await generate(office, "firewall", forti, vpn=True)).json()["steps"] == 21
    assert sorted(await titles_of(office, sophos)) == sorted(file_titles("firewall-sophos"))
    assert sorted(await titles_of(office, forti)) == sorted(file_titles("firewall-fortigate"))
    async with office.database.sessions() as session:
        assert (await session.execute(select(func.count()).select_from(ProjectChecklist))).scalar_one() == 2


async def test_an_existing_setup_of_a_firewall_still_says_reconfiguration_is_not_available(office: Office) -> None:
    await seed_all(office)
    module = await add_module(office, "firewall", [SOPHOS, SOPHOS_SETUP])
    answer = await options_of(office, "firewall", module, "existing")
    assert (answer["available"], answer["unavailable"]) == (False, "reconfiguration")
    refused = await generate(office, "firewall", module, "existing")
    assert (refused.status_code, refused.json()["code"]) == (404, "reconfiguration_not_available")
    nas = await add_module(office, "nas", NAS_LINES)
    assert (await options_of(office, "nas", nas, "existing"))["unavailable"] == "reconfiguration"


async def test_other_modules_are_unchanged_and_still_fall_back_to_the_general_set(office: Office) -> None:
    await seed_all(office)
    assert (await generate(office, "backup", None)).json()["steps"] == 12
    assert (await options_of(office, "backup", None))["unavailable"] is None

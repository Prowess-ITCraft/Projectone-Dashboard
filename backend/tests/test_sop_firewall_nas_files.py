"""The shipped step lists of the FortiGate firewall, the Sophos firewall and the NAS: their shape (what the seed script
needs), their evidence hints (no secret is asked for), and that the seed script loads them."""

import importlib.util
import json
import re
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import select

from app.db import Database
from app.models import SopSet, SopVersion
from app.services import sop
from tests.conftest import BACKEND

DATA = Path(BACKEND) / "scripts" / "data"
FILES = {
    "sop_firewall_fortigate_new.json": ("firewall-fortigate-installation-new", "firewall-fortigate", 23),
    "sop_firewall_sophos_new.json": ("firewall-sophos-installation-new", "firewall-sophos", 24),
    "sop_nas_new.json": ("nas-installation-new", "nas", 15),
}
PHASES = {"installation", "configuration"}
# a hint may name these only to say they must not be shown or uploaded
SECRETS = re.compile(r"password|licen[cs]e key|serial|backup file", re.IGNORECASE)
NOT_SHOWN = re.compile(r"\b(do not|don't|never)\s+(show|upload)\b", re.IGNORECASE)


def definition(name: str) -> dict[str, Any]:
    data: dict[str, Any] = json.loads((DATA / name).read_text(encoding="utf-8"))
    return data


@pytest.mark.parametrize("name", FILES)
def test_the_header_is_what_the_seed_script_reads(name: str) -> None:
    key, module_type, count = FILES[name]
    data = definition(name)
    assert {k: data[k] for k in ("key", "module_type", "work_type", "version")} == {
        "key": key,
        "module_type": module_type,
        "work_type": "new",
        "version": 1,
    }
    assert data["name"].strip() and len(data["steps"]) == count


@pytest.mark.parametrize("name", FILES)
def test_every_step_has_a_phase_a_title_and_an_evidence_rule(name: str) -> None:
    steps = definition(name)["steps"]
    for step in steps:
        assert step["phase"] in PHASES
        assert isinstance(step["title"], str) and 0 < len(step["title"].strip()) <= 300
        assert isinstance(step["evidence_required"], bool)
        points = step.get("params", {}).get("sub_points", [])
        assert isinstance(points, list) and all(isinstance(p, str) and p.strip() for p in points)
    # the installation steps come first, then the configuration steps, and a title is not repeated inside a phase
    phases = [s["phase"] for s in steps]
    assert phases == sorted(phases, key=lambda p: p != "installation")
    assert len({(s["phase"], s["title"]) for s in steps}) == len(steps)


@pytest.mark.parametrize("name", FILES)
def test_a_step_that_needs_evidence_has_a_hint_and_one_that_does_not_has_none(name: str) -> None:
    for step in definition(name)["steps"]:
        hint = step.get("evidence_hint", "")
        assert bool(hint.strip()) == step["evidence_required"], step["title"]


@pytest.mark.parametrize("name", FILES)
def test_no_hint_asks_to_show_a_password_a_licence_key_or_a_serial_number(name: str) -> None:
    for step in definition(name)["steps"]:
        hint = step.get("evidence_hint", "")
        if SECRETS.search(hint):
            assert NOT_SHOWN.search(hint), f"{step['title']}: {hint}"


@pytest.mark.parametrize("name", ["sop_firewall_fortigate_new.json", "sop_firewall_sophos_new.json"])
def test_the_configuration_backup_hints_say_not_to_upload_the_file(name: str) -> None:
    backups = [
        s for s in definition(name)["steps"] if re.search(r"\bbackup\b", s.get("evidence_hint", ""), re.IGNORECASE)
    ]
    assert backups
    for step in backups:
        assert re.search(r"do not upload the backup file", step["evidence_hint"], re.IGNORECASE), step["title"]


async def test_the_seed_script_loads_the_three_sets_with_their_steps(database: Database) -> None:
    spec = importlib.util.spec_from_file_location("seed_sop", Path(BACKEND) / "scripts" / "seed_sop.py")
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    assert set(FILES) <= set(module.DEFAULT_FILES)
    async with database.sessions() as session, session.begin():
        for name in FILES:
            assert await module.seed_set(session, module.load_definition(DATA / name)) is True
    async with database.sessions() as session:
        for name, (key, module_type, count) in FILES.items():
            found = (await session.execute(select(SopSet).where(SopSet.key == key))).scalar_one()
            assert (found.module_type, found.work_type) == (module_type, "new")
            version = (await session.execute(select(SopVersion).where(SopVersion.sop_set_id == found.id))).scalar_one()
            assert version.status == "published"
            steps = await sop.steps_of(session, version.id)
            assert len(steps) == count
            assert [(s.phase, s.title) for s in steps] == [(s["phase"], s["title"]) for s in definition(name)["steps"]]
            assert [s.evidence_required for s in steps] == [s["evidence_required"] for s in definition(name)["steps"]]


VPN_STEPS = {
    "sop_firewall_fortigate_new.json": [
        "SSL VPN or IPsec remote access: create a user",
        "Remote access VPN: for SSL VPN or for IPsec",
        "Create a policy from the VPN interface to LAN",
    ],
    "sop_firewall_sophos_new.json": [
        "VPN: for SSL VPN remote access, create users",
        "Configure > Remote access VPN > SSL VPN > Add",
        "Users download the client",
        "For site-to-site, use Site-to-site VPN > IPsec",
        "Add a rule for VPN",
    ],
}


@pytest.mark.parametrize(("name", "starts"), VPN_STEPS.items())
def test_the_vpn_steps_are_copied_only_when_the_vpn_answer_is_yes(name: str, starts: list[str]) -> None:
    steps = definition(name)["steps"]
    asking = [s for s in steps if s.get("params", {}).get("when") == {"option": "vpn"}]
    assert [s["title"] for s in steps if s["title"].startswith(tuple(starts))] == [s["title"] for s in asking]
    # nothing else depends on an answer, so the count with No is the whole list less these
    assert [s for s in steps if "when" in s.get("params", {}) and s not in asking] == []
    assert len(steps) - len(asking) == {"sop_firewall_fortigate_new.json": 20, "sop_firewall_sophos_new.json": 19}[name]


@pytest.mark.parametrize(
    ("name", "start"),
    [
        ("sop_firewall_fortigate_new.json", "SSL VPN or IPsec remote access: create a user"),
        ("sop_firewall_sophos_new.json", "VPN: for SSL VPN remote access, create users"),
    ],
)
def test_the_vpn_user_step_shows_the_vpn_users_list_of_the_customers_sheet(name: str, start: str) -> None:
    (step,) = [s for s in definition(name)["steps"] if s["title"].startswith(start)]
    assert step["params"]["lookup"] == {"table": "firewall_policy", "view": "vpn"}
    assert step["params"]["when"] == {"option": "vpn"}


def test_only_the_sophos_site_to_site_step_can_be_skipped_and_it_still_asks_the_vpn_question() -> None:
    for name in FILES:
        for step in definition(name)["steps"]:
            params = step.get("params", {})
            site = step["title"].startswith("For site-to-site")
            assert (params.get("optional") is True and params.get("skip_with_reason") is True) == (
                site and name == "sop_firewall_sophos_new.json"
            ), step["title"]
            assert ("optional" in params or "skip_with_reason" in params) == (
                site and name == "sop_firewall_sophos_new.json"
            )
            if site:
                assert params["when"] == {"option": "vpn"}

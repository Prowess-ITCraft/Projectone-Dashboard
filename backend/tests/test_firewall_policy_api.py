"""The firewall policy sheet of a project: who may upload and read it, versions per kind, storage, the audit entry,
the alerts, and that the domain lookup beside it is not touched. Generated files, invented data (customer XXXXXX)."""

import base64
import json
import logging
from typing import Any

import pytest
from sqlalchemy import select

from app.models import AuditLog, ProjectLookup, StoredFile
from tests.test_firewall_policy_parser import HEADER, as_csv, as_xlsx, cells, preface, user
from tests.test_lookups import BODY as DOMAIN_BODY
from tests.test_lookups import Office
from tests.test_lookups import office as office  # the fixture

ROWS: list[list[Any]] = [
    *preface(),
    user(1, values=cells(allow_ssl_vpn="Y"), remark="Home office"),
    ["Vashi - HO"],
    user(2, "Dept B", values=cells("Normal", allow_teams="}", allow_ssl_vpn="as per requirement")),
    user(3, values=cells(allow_ssl_vpn="N")),
]


def body(rows: list[list[Any]] | None = None, name: str = "Policy.xlsx") -> dict[str, str]:
    data = as_csv(rows or ROWS) if name.endswith(".csv") else as_xlsx(rows or ROWS)
    return {"name": name, "content": base64.b64encode(data).decode()}


def url(office: Office, tail: str = "") -> str:
    return f"/projects/{office.project}/lookups/firewall_policy{tail}"


async def upload(office: Office, payload: dict[str, str] | None = None) -> Any:
    return await office.admin.post(url(office), json=payload or body())


async def test_only_an_admin_previews_and_uploads(office: Office) -> None:
    preview = await office.admin.post(url(office, "/preview"), json=body())
    assert preview.status_code == 200, preview.text
    shown = preview.json()
    assert (shown["customer_name"], shown["location"]) == ("XXXXXX", "Site A")
    assert shown["counts"] == {"users": 3, "departments": 2, "locations": 1}
    assert [w["code"] for w in shown["warnings"]] == ["to_be_confirmed"]
    assert set(shown["views"]) == {"summary", "policy_groups", "vpn", "full"}
    assert await office.count(ProjectLookup) == 0 and await office.count(StoredFile) == 0  # nothing saved
    for tail in ("/preview", ""):
        assert (await office.eng["first"].post(url(office, tail), json=body())).status_code == 403
        assert (await office.eng["never"].post(url(office, tail), json=body())).status_code == 404
    assert await office.count(ProjectLookup) == 0


async def test_the_three_views_are_returned_as_tables_and_as_details(office: Office) -> None:
    saved = await upload(office)
    assert saved.status_code == 201, saved.text
    got = (await office.admin.get(url(office))).json()["lookup"]
    details = got["details"]
    assert details["summary"]["users"] == 3 and details["summary"]["users_to_confirm"] == 1
    assert details["summary"]["locations"] == [{"name": "Vashi - HO", "users": 2}]
    assert [g["name"] for g in details["policy_groups"]] == ["Group 1", "Group 2", "Group 3"]
    assert [u["user_name"] for u in details["vpn"]["allowed"]] == ["User 01"]
    assert details["vpn"]["allowed"][0]["remark"] == "Home office"
    assert [(u["user_name"], u["value"]) for u in details["vpn"]["to_confirm"]] == [("User 02", "as per requirement")]
    assert got["views"]["vpn"]["rows"][0][:2] == ["Allowed", "User 01"]
    assert got["views"]["policy_groups"]["columns"][0] == "Group"


async def test_who_reads_the_sheet(office: Office) -> None:
    assert (await office.eng["first"].get(url(office))).json() == {"lookup": None}
    assert (await upload(office)).status_code == 201
    mine = (await office.eng["first"].get(url(office))).json()["lookup"]
    assert (mine["version"], mine["file_name"], mine["uploaded_by_name"]) == (1, "Policy.xlsx", "Boss")
    assert mine["warnings"] == []  # for the Admin only
    assert (await office.admin.get(url(office))).json()["lookup"]["warnings"]
    assert (await office.eng["never"].get(url(office))).status_code == 404
    for status in ("on_hold", "closed", "cancelled"):  # still readable once the project is not in progress
        await office.set_status(status)
        assert (await office.eng["first"].get(url(office))).status_code == 200


@pytest.mark.parametrize("status", ["on_hold", "closed", "cancelled"])
async def test_no_upload_unless_the_project_is_in_progress(office: Office, status: str) -> None:
    await office.set_status(status)
    refused = await upload(office)
    assert refused.status_code == 409 and refused.json()["code"] == "project_locked"
    assert await office.count(ProjectLookup) == 0 and await office.count(StoredFile) == 0


async def test_a_bad_file_is_refused_with_a_clear_message_and_nothing_is_stored(office: Office) -> None:
    no_header = body([["Customer Name : XXXXXX"], ["User", "Dept"], ["User 01", "Dept A"]], "Policy.csv")
    refused = await upload(office, no_header)
    assert refused.status_code == 400 and refused.json()["code"] == "header_not_found"
    assert "User Name, Department" in refused.json()["message"]
    for payload, status in (
        ({"name": "a.xls", "content": no_header["content"]}, 415),
        ({"name": "a.xlsx", "content": "not base64!!"}, 400),
        ({"name": "a.xlsx", "content": base64.b64encode(b"hello").decode()}, 415),
        ({"name": "a.xlsx", "content": "A" * (8 * 1024 * 1024)}, 413),
    ):
        assert (await upload(office, payload)).status_code == status
    assert await office.count(ProjectLookup) == 0 and await office.count(StoredFile) == 0


async def test_a_new_upload_is_a_new_version_and_csv_and_xlsx_give_the_same_table(office: Office) -> None:
    assert (await upload(office)).json()["version"] == 1
    from_excel = (await office.admin.get(url(office))).json()["lookup"]
    second = await upload(office, body(name="Corrected.csv"))
    assert second.status_code == 201 and second.json()["version"] == 2
    from_csv = (await office.admin.get(url(office))).json()["lookup"]
    assert (from_csv["version"], from_csv["file_name"]) == (2, "Corrected.csv")
    for key in ("views", "details", "counts", "customer_name", "location"):
        assert from_csv[key] == from_excel[key]
    assert await office.count(ProjectLookup) == 2 and await office.count(StoredFile) == 2
    async with office.database.sessions() as session:
        types = sorted((await session.execute(select(StoredFile.media_type))).scalars().all())
    assert types == ["application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", "text/csv"]


async def test_the_two_kinds_have_their_own_versions_and_the_domain_lookup_is_untouched(office: Office) -> None:
    domain = await office.upload()
    assert domain.status_code == 201 and domain.json()["version"] == 1
    assert (await upload(office)).json()["version"] == 1  # its own count
    assert (await office.upload()).json()["version"] == 2
    assert (await upload(office)).json()["version"] == 2
    still = (await office.admin.get(office.url())).json()["lookup"]
    assert (still["version"], still["file_name"], still["counts"]["users"]) == (2, DOMAIN_BODY["name"], 47)
    assert (await office.admin.get(url(office))).json()["lookup"]["counts"]["users"] == 3
    async with office.database.sessions() as session:
        kinds = sorted((await session.execute(select(ProjectLookup.kind))).scalars().all())
    assert kinds == ["domain", "domain", "firewall_policy", "firewall_policy"]


async def test_the_audit_entry_and_the_logs_hold_nothing_from_the_table(
    office: Office, caplog: pytest.LogCaptureFixture
) -> None:
    with caplog.at_level(logging.DEBUG):
        assert (await upload(office)).status_code == 201
    async with office.database.sessions() as session:
        entry = (await session.execute(select(AuditLog).where(AuditLog.action == "lookup_uploaded"))).scalar_one()
    details = entry.details or {}
    assert (details["lookupKind"], details["version"], details["fileType"]) == ("firewall_policy", 1, "xlsx")
    assert details["counts"] == {"users": 3, "departments": 2, "locations": 1, "warnings": 1}
    assert details["actor"]["name"] == "Boss"
    written = json.dumps([entry.details, entry.before, entry.after, entry.subject_label, entry.reason])
    for secret in ("User 01", "Dept B", "Vashi", "as per requirement", "Home office"):
        assert secret not in written
        assert secret not in "".join(r.getMessage() for r in caplog.records if r.name.startswith("projectone"))


async def test_only_the_engineers_assigned_now_are_alerted(office: Office) -> None:
    handover = {"from": office.ids["first"], "to": office.ids["second"]}
    assert (await office.admin.post(f"/projects/{office.project}/reassign", json=handover)).status_code == 200

    async def alerts(who: str) -> list[tuple[str, str]]:
        items = (await office.eng[who].get("/notifications")).json()["items"]
        return [(n["title"], n["message"]) for n in items if n["title"].startswith("Firewall policy")]

    await upload(office)
    await upload(office)
    assert sorted(t for t, _ in await alerts("second")) == [
        "Firewall policy sheet added",
        "Firewall policy sheet updated",
    ]
    assert all("PRJ-2026-0042" in m and "User" not in m for _, m in await alerts("second"))
    assert await alerts("first") == [] and await alerts("never") == []


async def test_a_sheet_with_an_unknown_allow_column_and_a_different_order_is_saved(office: Office) -> None:
    header = ["User Name", "Department", "Allow Gaming", *[h for h in HEADER[3:] if "Bandwidth" in h]]
    rows = [*preface(header=header), ["User 01", "Dept A", "Y", "High"]]
    saved = await upload(office, body(rows))
    assert saved.status_code == 201, saved.text
    pattern = saved.json()["details"]["policy_groups"][0]["pattern"]
    assert [p["label"] for p in pattern] == ["Allow Gaming", "Bandwidth Allocation"]

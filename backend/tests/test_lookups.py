"""The lookup table of a project: who may upload and read it, versions, alerts, the audit entry, and which checklist
steps show which view (read live from the newest published SOP)."""

import base64
import copy
import importlib.util
import json
import logging
import uuid
from pathlib import Path
from typing import Any

import httpx
import pytest
from sqlalchemy import func, select, update

from app.db import Database
from app.models import AuditLog, ChecklistStep, Project, ProjectLookup, SopSet, SopStep, SopVersion, StoredFile
from tests.conftest import BACKEND, Clients
from tests.test_accounts_and_access import create_project, make_user, signed_in

SAMPLE = (Path(__file__).parent / "data" / "domain_lookup_sample.xlsx").read_bytes()
BODY = {"name": "Domain sheet.xlsx", "content": base64.b64encode(SAMPLE).decode()}
VIEWS_BY_TITLE = {
    "Open AD users and define OUs": "departments",
    "Create departments and users": "users",
    "Define groups for every department": "groups",
    "File and folder creation (data)": "folders",
    "User mapping: file and folder permissions": "rights",
    "Group policies creation: fine-tune user policies": "policies",
}
CSV_SAMPLE = (Path(__file__).parent / "data" / "domain_lookup_sample.csv").read_bytes()
CSV_BODY = {"name": "Domain sheet.csv", "content": base64.b64encode(CSV_SAMPLE).decode()}
PNG = base64.b64encode(b"\x89PNG\r\n\x1a\n" + b"0" * 64).decode()


def _seed_module() -> Any:
    spec = importlib.util.spec_from_file_location("seed_sop", Path(BACKEND) / "scripts" / "seed_sop.py")
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def server_definition(version: int) -> dict[str, Any]:
    """The server set as shipped (version 5), versions 4 and 3 as they were shipped, or an older one: 2 without the
    params of version 3, 1 also without the lookup params."""
    shipped = Path(BACKEND) / "scripts" / "data" / "sop_server_new.json"
    kept = Path(__file__).parent / "data" / f"sop_server_new_v{max(version, 3)}.json"
    path = shipped if version == 5 else kept
    data: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    assert data["version"] == max(version, 3)
    if version >= 3:
        return data
    data = copy.deepcopy(data) | {"version": version}
    for step in data["steps"]:
        params = step.get("params", {})
        for key in ("slots", "sub_points", "required_fields", "skip_with_reason"):
            params.pop(key, None)
        if step["title"] == "Network teaming":
            step["params"] = {"optional": True}
        if version == 1:
            params.pop("lookup", None)
    return data


async def seed(database: Database, definition: dict[str, Any]) -> bool:
    module = _seed_module()
    async with database.sessions() as session, session.begin():
        return bool(await module.seed_set(session, definition))


class Office:
    def __init__(self, database: Database, admin: httpx.AsyncClient, eng: dict[str, httpx.AsyncClient], project: str):
        self.database, self.admin, self.eng, self.project = database, admin, eng, project
        self.ids: dict[str, str] = {}

    def url(self, tail: str = "") -> str:
        return f"/projects/{self.project}/lookups/domain{tail}"

    async def upload(self, body: dict[str, str] | None = None) -> httpx.Response:
        return await self.admin.post(self.url(), json=body or BODY)

    async def checklist(self, module_type: str = "server", *, publish: bool = True) -> str:
        base = f"/projects/{self.project}/checklists"
        made = await self.admin.post(base, json={"module_type": module_type, "work_type": "new"})
        assert made.status_code == 201, made.text
        if publish:
            assert (await self.admin.post(f"{base}/{made.json()['id']}/publish")).status_code == 204
        return str(made.json()["id"])

    async def steps(self, who: str = "first") -> list[dict[str, Any]]:
        response = await self.eng[who].get(f"/projects/{self.project}/checklist")
        assert response.status_code == 200, response.text
        steps: list[dict[str, Any]] = response.json()["steps"]
        return steps

    async def shown(self) -> dict[str, str]:
        return {s["title"]: s["lookup"]["view"] for s in await self.steps() if s["lookup"]}

    async def finish(self, step: str) -> None:
        url = f"/projects/{self.project}/checklist/steps/{step}"
        asked = next(s for s in await self.steps() if s["id"] == step)["settings"] or {}
        if asked.get("asks_server_name"):
            saved = await self.eng["first"].put(f"{url}/server-name", json={"name": "Server one"})
            assert saved.status_code == 204, saved.text
        assert (await self.eng["first"].post(f"{url}/complete")).status_code == 204
        for slot in [s["key"] for s in asked.get("evidence_slots", [])] or [None]:
            evidence = {"name": "a.png", "content": PNG} | ({"slot": slot} if slot else {})
            assert (await self.eng["first"].post(f"{url}/evidence", json=evidence)).status_code == 204
        assert (await self.eng["first"].post(f"{url}/complete")).status_code == 204

    async def set_status(self, status: str) -> None:
        async with self.database.sessions() as session, session.begin():
            await session.execute(update(Project).where(Project.id == uuid.UUID(self.project)).values(status=status))

    async def count(self, model: type) -> int:
        async with self.database.sessions() as session:
            return int((await session.execute(select(func.count()).select_from(model))).scalar_one())


@pytest.fixture
async def office(make_client: Clients, database: Database) -> Office:
    """An Admin; engineer `first` assigned to the project, `second` and `never` not."""
    await make_user(database, "boss@test.com", "admin", name="Boss")
    ids = {}
    for key in ("first", "second", "never"):
        ids[key] = str(await make_user(database, f"{key}@test.com", "engineer", name=f"Eng {key}"))
    admin = await signed_in(make_client, "boss@test.com")
    project = await create_project(admin, "PRJ-2026-0042", "Acme Ltd")
    clients = {key: await signed_in(make_client, f"{key}@test.com") for key in ids}
    office = Office(database, admin, clients, project)
    office.ids = ids
    put = await admin.put(f"/projects/{project}/assignments", json={"engineer_ids": [ids["first"]]})
    assert put.status_code == 200
    return office


# who may do what


async def test_only_an_admin_previews_and_uploads(office: Office) -> None:
    preview = await office.admin.post(office.url("/preview"), json=BODY)
    assert preview.status_code == 200, preview.text
    shown = preview.json()
    assert (shown["customer_name"], shown["location"]) == ("XXXXXX", "XXXXXX")
    assert shown["counts"] == {"users": 47, "departments": 20, "locations": 2}
    assert {"error_value", "empty_designation", "similar_departments"} <= {w["code"] for w in shown["warnings"]}
    assert await office.count(ProjectLookup) == 0 and await office.count(StoredFile) == 0  # nothing saved

    for url in (office.url("/preview"), office.url()):
        assert (await office.eng["first"].post(url, json=BODY)).status_code == 403
        assert (await office.eng["never"].post(url, json=BODY)).status_code == 404
    assert await office.count(ProjectLookup) == 0


async def test_who_reads_the_lookup(office: Office) -> None:
    assert (await office.eng["first"].get(office.url())).json() == {"lookup": None}
    assert (await office.upload()).status_code == 201
    mine = (await office.eng["first"].get(office.url())).json()["lookup"]
    assert (mine["version"], mine["file_name"], mine["uploaded_by_name"]) == (1, "Domain sheet.xlsx", "Boss")
    assert mine["uploaded_at"] and len(mine["views"]["users"]["rows"]) == 47
    assert mine["warnings"] == []  # for the Admin only
    assert (await office.admin.get(office.url())).json()["lookup"]["warnings"]
    assert (await office.eng["never"].get(office.url())).status_code == 404

    handover = {"from": office.ids["first"], "to": office.ids["second"]}
    assert (await office.admin.post(f"/projects/{office.project}/reassign", json=handover)).status_code == 200
    assert (await office.eng["first"].get(office.url())).status_code == 200  # handed over, view only
    await office.set_status("on_hold")
    assert (await office.eng["first"].get(office.url())).status_code == 200
    for status in ("closed", "cancelled"):  # still readable once the project has ended
        await office.set_status(status)
        assert (await office.eng["first"].get(office.url())).status_code == 200
    assert (await office.eng["never"].get(office.url())).status_code == 404


@pytest.mark.parametrize("status", ["on_hold", "closed", "cancelled"])
async def test_no_upload_unless_the_project_is_in_progress(office: Office, status: str) -> None:
    await office.set_status(status)
    refused = await office.upload()
    assert refused.status_code == 409 and refused.json()["code"] == "project_locked"
    assert await office.count(ProjectLookup) == 0 and await office.count(StoredFile) == 0


async def test_a_bad_file_is_refused_and_nothing_is_stored(office: Office) -> None:
    for body, status in (
        ({"name": "a.xls", "content": BODY["content"]}, 415),
        ({"name": "a.xlsx", "content": "not base64!!"}, 400),
        ({"name": "a.xlsx", "content": base64.b64encode(b"hello").decode()}, 415),
        ({"name": "a.xlsx", "content": "A" * (8 * 1024 * 1024)}, 413),
    ):
        assert (await office.upload(body)).status_code == status
    assert await office.count(ProjectLookup) == 0 and await office.count(StoredFile) == 0


async def test_a_new_upload_is_a_new_version_and_the_old_one_is_kept(office: Office) -> None:
    assert (await office.upload()).json()["version"] == 1
    second = await office.upload({"name": "Corrected.xlsx", "content": BODY["content"]})
    assert second.status_code == 201 and second.json()["version"] == 2
    now = (await office.admin.get(office.url())).json()["lookup"]
    assert (now["version"], now["file_name"]) == (2, "Corrected.xlsx")
    assert await office.count(ProjectLookup) == 2 and await office.count(StoredFile) == 2
    async with office.database.sessions() as session:
        stored = (await session.execute(select(StoredFile.content))).scalars().all()
    assert all(content == SAMPLE for content in stored)  # the original, as uploaded


async def test_a_csv_upload_gives_the_same_table_and_either_type_makes_the_next_version(office: Office) -> None:
    assert (await office.admin.post(office.url("/preview"), json=CSV_BODY)).status_code == 200
    assert (await office.upload()).status_code == 201
    from_excel = (await office.eng["first"].get(office.url())).json()["lookup"]
    assert (await office.upload(CSV_BODY)).json()["version"] == 2
    from_csv = (await office.eng["first"].get(office.url())).json()["lookup"]
    assert (from_csv["version"], from_csv["file_name"]) == (2, "Domain sheet.csv")
    for key in ("views", "counts", "customer_name", "location"):
        assert from_csv[key] == from_excel[key]
    assert (await office.upload()).json()["version"] == 3
    async with office.database.sessions() as session:
        files = (await session.execute(select(StoredFile.media_type, StoredFile.content))).all()
        entries = (await session.execute(select(AuditLog).where(AuditLog.action == "lookup_uploaded"))).scalars()
        kinds = sorted((e.details or {})["fileType"] for e in entries)
    assert ("text/csv", CSV_SAMPLE) in [tuple(f) for f in files]
    assert kinds == ["csv", "xlsx", "xlsx"]


async def test_the_audit_entry_and_the_logs_hold_nothing_from_the_table(
    office: Office, caplog: pytest.LogCaptureFixture
) -> None:
    with caplog.at_level(logging.DEBUG):
        assert (await office.upload()).status_code == 201
    async with office.database.sessions() as session:
        entry = (await session.execute(select(AuditLog).where(AuditLog.action == "lookup_uploaded"))).scalar_one()
    assert entry.details is not None and entry.details["version"] == 1
    assert entry.details["fileName"] == "Domain sheet.xlsx" and entry.details["counts"]["users"] == 47
    assert entry.details["fileType"] == "xlsx"
    assert entry.details["actor"]["name"] == "Boss"
    written = json.dumps([entry.details, entry.before, entry.after, entry.subject_label, entry.reason])
    for secret in ("User1", "Accounts", "Disscuss", "XXXXX"):
        assert secret not in written
        assert secret not in "".join(r.getMessage() for r in caplog.records if r.name.startswith("projectone"))


async def test_only_the_engineers_assigned_now_are_alerted(office: Office) -> None:
    handover = {"from": office.ids["first"], "to": office.ids["second"]}
    assert (await office.admin.post(f"/projects/{office.project}/reassign", json=handover)).status_code == 200

    async def alerts(who: str) -> list[tuple[str, str]]:
        items = (await office.eng[who].get("/notifications")).json()["items"]
        return [(n["title"], n["message"]) for n in items if n["title"].startswith("Lookup")]

    await office.upload()
    await office.upload()
    assert sorted(title for title, _ in await alerts("second")) == ["Lookup table added", "Lookup table updated"]
    assert all("PRJ-2026-0042" in message and "User" not in message for _, message in await alerts("second"))
    assert await alerts("first") == [] and await alerts("never") == []


# the seed


async def test_the_seed_adds_version_2_beside_version_1_once(database: Database) -> None:
    assert await seed(database, server_definition(1)) is True
    async with database.sessions() as session:
        first = (await session.execute(select(SopVersion))).scalar_one()
        before = (await session.execute(select(SopStep.id, SopStep.title, SopStep.params))).all()
    assert await seed(database, server_definition(2)) is True
    assert await seed(database, server_definition(2)) is False
    assert await seed(database, server_definition(1)) is False
    async with database.sessions() as session:
        versions = (await session.execute(select(SopVersion).order_by(SopVersion.version))).scalars().all()
        assert [(v.version, v.status) for v in versions] == [(1, "published"), (2, "published")]
        assert versions[0].id == first.id and versions[0].published_at == first.published_at
        kept = (
            await session.execute(
                select(SopStep.id, SopStep.title, SopStep.params).where(SopStep.version_id == first.id)
            )
        ).all()
        assert sorted(kept) == sorted(before)
        assert (await session.execute(select(func.count()).select_from(SopSet))).scalar_one() == 1
        assert (await session.execute(select(func.count()).select_from(SopStep))).scalar_one() == 66


# which steps show which view


async def test_a_checklist_from_version_1_shows_the_views_once_version_2_is_there(office: Office) -> None:
    await seed(office.database, server_definition(1))
    await office.checklist()
    async with office.database.sessions() as session:
        copied = (await session.execute(select(ChecklistStep.id, ChecklistStep.sop_version_id))).all()
    assert await office.shown() == {}
    await seed(office.database, server_definition(2))
    assert await office.shown() == VIEWS_BY_TITLE
    assert all(s["lookup"]["table"] == "domain" for s in await office.steps() if s["lookup"])
    async with office.database.sessions() as session:  # nothing was copied into or regenerated in the checklist
        after = (await session.execute(select(ChecklistStep.id, ChecklistStep.sop_version_id))).all()
    assert sorted(after) == sorted(copied)


async def test_before_an_upload_the_steps_have_the_lookup_and_the_table_is_empty(office: Office) -> None:
    await seed(office.database, server_definition(2))
    await office.checklist()
    assert await office.shown() == VIEWS_BY_TITLE
    assert (await office.eng["first"].get(office.url())).json() == {"lookup": None}


async def test_a_lookup_uploaded_after_work_has_started_shows_also_on_completed_steps(office: Office) -> None:
    await seed(office.database, server_definition(2))
    await office.checklist()
    steps = await office.steps()
    last = next(i for i, s in enumerate(steps) if s["title"] == "Open AD users and define OUs")
    for step in steps[: last + 1]:
        await office.finish(step["id"])
    before = await office.steps()
    assert (await office.upload()).status_code == 201
    after = await office.steps()
    assert after == before  # the upload changes no step
    done = {s["title"]: s["lookup"] for s in after if s["state"] == "complete" and s["lookup"]}
    assert done == {"Open AD users and define OUs": {"table": "domain", "view": "departments"}}
    assert (await office.eng["first"].get(office.url())).json()["lookup"]["version"] == 1


async def test_other_sets_and_added_steps_have_no_lookup(office: Office) -> None:
    await seed(office.database, server_definition(2))
    other = {"key": "backup", "name": "Backup", "module_type": "backup", "work_type": "new", "version": 1}
    await seed(office.database, other | {"steps": ["Create departments and users"]})
    backup = await office.checklist("backup")
    assert await office.shown() == {}
    added = await office.eng["first"].post(
        f"/projects/{office.project}/checklists/{backup}/added-steps",
        json={"title": "Open AD users and define OUs", "reason": "Needed at this customer"},
    )
    assert added.status_code == 201, added.text
    assert await office.shown() == {}

    # a second project with a server checklist: its standard steps show views, a step added under the same title not
    office.project = await create_project(office.admin, "PRJ-2026-0043", "Beta Ltd")
    put = await office.admin.put(
        f"/projects/{office.project}/assignments", json={"engineer_ids": [office.ids["first"]]}
    )
    assert put.status_code == 200
    server = await office.checklist()
    added = await office.eng["first"].post(
        f"/projects/{office.project}/checklists/{server}/added-steps",
        json={"title": "Create departments and users", "reason": "Needed at this customer"},
    )
    assert added.status_code == 201, added.text
    mine = next(s for s in await office.steps() if s["id"] == added.json()["id"])
    assert mine["lookup"] is None

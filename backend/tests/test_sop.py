"""SOP step sets: choosing a set, draft and published versions, the one-way copy into a project's checklist, who may do
what, and the seed script (ADR 0007). Sets here are temporary test data; the app itself ships none."""

import importlib.util
import uuid
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError

from app.db import Database
from app.errors import AppError
from app.models import AuditLog, ChecklistStep, Project, SopSet, SopStep, SopVersion, User
from app.services import sop
from tests.conftest import BACKEND, Clients
from tests.test_accounts_and_access import create_project, make_user, signed_in
from tests.test_checklist import PNG, b64, published_checklist

GENERAL = {"module_type": None, "work_type": "new"}


async def user_of(database: Database, email: str) -> User:
    async with database.sessions() as session:
        found = (await session.execute(select(User).where(User.email == email))).scalar_one()
        session.expunge(found)
        return found


async def published_set(
    database: Database,
    admin: User,
    key: str,
    *,
    module_type: str | None = None,
    work_type: str = "new",
    titles: tuple[str, ...] = ("One", "Two", "Three"),
    evidence_required: bool = True,
) -> tuple[uuid.UUID, uuid.UUID]:
    """A set with one published version holding the given steps. Returns the set id and the version id."""
    async with database.sessions() as session, session.begin():
        made = await sop.create_set(
            session, admin, key=key, name=key.title(), module_type=module_type, work_type=work_type
        )
        draft = await sop.create_draft(session, admin, made.id)
        for title in titles:
            await sop.add_step(
                session, admin, draft.id, phase="installation", title=title, evidence_required=evidence_required
            )
        await sop.publish(session, admin, draft.id)
        return made.id, draft.id


@pytest.fixture
async def admin(database: Database) -> User:
    await make_user(database, "admin@test.com", "admin")
    return await user_of(database, "admin@test.com")


# choosing a set


async def test_resolve_prefers_the_exact_set_and_falls_back_to_the_general_one(database: Database, admin: User) -> None:
    await published_set(database, admin, "general", titles=("G1", "G2"))
    await published_set(database, admin, "backup", module_type="backup", titles=("B1",))
    await published_set(database, admin, "general-existing", work_type="existing", titles=("E1",))
    async with database.sessions() as session:
        exact = await sop.resolve(session, "backup", "new")
        assert exact is not None and [s.title for s in exact.steps] == ["B1"]
        fallback = await sop.resolve(session, "firewall", "new")
        assert fallback is not None and [s.title for s in fallback.steps] == ["G1", "G2"]
        no_module = await sop.resolve(session, None, "new")
        assert no_module is not None and no_module.sop_set.key == "general"
        existing = await sop.resolve(session, "backup", "existing")  # the exact pair is absent, so the general one
        assert existing is not None and existing.sop_set.key == "general-existing"


async def test_resolve_ignores_an_unpublished_set_and_uses_the_newest_version(database: Database, admin: User) -> None:
    set_id, _ = await published_set(database, admin, "general", titles=("Old",))
    async with database.sessions() as session, session.begin():
        await sop.create_set(session, admin, key="draft-only", name="Draft only", module_type="backup", work_type="new")
        draft = await sop.create_draft(session, admin, set_id)
        await sop.add_step(session, admin, draft.id, phase="installation", title="New")
        draft_id = draft.id
    async with database.sessions() as session:
        before = await sop.resolve(session, "backup", "new")  # the draft-only set has nothing published
        assert before is not None and before.sop_set.key == "general" and [s.title for s in before.steps] == ["Old"]
    async with database.sessions() as session, session.begin():
        await sop.publish(session, admin, draft_id)
    async with database.sessions() as session:
        after = await sop.resolve(session, "backup", "new")
        assert after is not None and after.version.version == 2 and [s.title for s in after.steps] == ["New"]


async def test_resolve_finds_nothing_when_nothing_is_published(database: Database, admin: User) -> None:
    async with database.sessions() as session:
        assert await sop.resolve(session, "backup", "new") is None


# draft and published versions


async def test_a_draft_can_be_edited_and_a_published_version_cannot(database: Database, admin: User) -> None:
    async with database.sessions() as session, session.begin():
        made = await sop.create_set(session, admin, key="s", name="S", module_type=None, work_type="new")
        draft = await sop.create_draft(session, admin, made.id)
        a = await sop.add_step(session, admin, draft.id, phase="installation", title="A")
        b = await sop.add_step(session, admin, draft.id, phase="installation", title="B", evidence_hint="show the rack")
        c = await sop.add_step(session, admin, draft.id, phase="configuration", title="C", params={"vlan": 10})
        assert (a.position, b.position, c.position) == (1, 2, 1)
        assert a.evidence_required is True and b.evidence_hint == "show the rack" and c.params == {"vlan": 10}
        await sop.edit_step(session, admin, draft.id, a.id, {"title": "A2", "evidence_required": False})
        await sop.reorder(session, admin, draft.id, [b.id, a.id, c.id])
        await sop.delete_step(session, admin, draft.id, c.id)
        titles = [(s.title, s.position) for s in await sop.steps_of(session, draft.id)]
        assert titles == [("B", 1), ("A2", 2)]
        await sop.publish(session, admin, draft.id)
        version_id, step_id = draft.id, a.id

    async with database.sessions() as session:
        with pytest.raises(AppError) as added:
            await sop.add_step(session, admin, version_id, phase="installation", title="Late")
        with pytest.raises(AppError) as edited:
            await sop.edit_step(session, admin, version_id, step_id, {"title": "Changed"})
        with pytest.raises(AppError) as deleted:
            await sop.delete_step(session, admin, version_id, step_id)
        with pytest.raises(AppError) as reordered:
            await sop.reorder(session, admin, version_id, [step_id])
        with pytest.raises(AppError) as republished:
            await sop.publish(session, admin, version_id)
        for refused in (added, edited, deleted, reordered, republished):
            assert refused.value.status == 409 and refused.value.code == "version_published"
        kept = await session.get(SopStep, step_id)
        assert kept is not None and kept.title == "A2" and kept.evidence_required is False


async def test_publishing_needs_a_step_and_a_set_has_one_draft_at_a_time(database: Database, admin: User) -> None:
    async with database.sessions() as session, session.begin():
        made = await sop.create_set(session, admin, key="s", name="S", module_type=None, work_type="new")
        draft = await sop.create_draft(session, admin, made.id)
        with pytest.raises(AppError) as empty:
            await sop.publish(session, admin, draft.id)
        with pytest.raises(AppError) as second:
            await sop.create_draft(session, admin, made.id)
        with pytest.raises(AppError) as duplicate:
            await sop.create_set(session, admin, key="s", name="Other", module_type=None, work_type="new")
        assert (empty.value.code, second.value.code, duplicate.value.code) == (
            "empty_version",
            "draft_exists",
            "sop_set_exists",
        )


async def test_the_table_refuses_a_second_copy_of_a_version_number(database: Database, admin: User) -> None:
    set_id, _ = await published_set(database, admin, "s")
    with pytest.raises(IntegrityError):
        async with database.sessions() as session, session.begin():
            session.add(SopVersion(sop_set_id=set_id, version=1, status="draft"))


# who may do what


async def test_an_engineer_cannot_manage_sops(database: Database, admin: User) -> None:
    await make_user(database, "eng@test.com", "engineer")
    engineer = await user_of(database, "eng@test.com")
    set_id, version_id = await published_set(database, admin, "s")
    async with database.sessions() as session:
        calls: list[Any] = [
            sop.create_set(session, engineer, key="x", name="X", module_type=None, work_type="new"),
            sop.create_draft(session, engineer, set_id),
            sop.add_step(session, engineer, version_id, phase="installation", title="X"),
            sop.publish(session, engineer, version_id),
            sop.list_sets(session, engineer),
        ]
        for call in calls:
            with pytest.raises(AppError) as refused:
                await call
            assert refused.value.status == 403


async def test_the_sop_routes_and_generation_are_for_an_admin_only(make_client: Clients, database: Database) -> None:
    await make_user(database, "admin@test.com", "admin")
    await make_user(database, "eng@test.com", "engineer")
    admin = await signed_in(make_client, "admin@test.com")
    eng = await signed_in(make_client, "eng@test.com")
    project = await create_project(admin, "PRJ-2026-0001", "Acme Ltd")
    eng_id = next(u["id"] for u in (await admin.get("/users")).json() if u["email"] == "eng@test.com")
    assert (await admin.put(f"/projects/{project}/assignments", json={"engineer_ids": [eng_id]})).status_code == 200
    set_id, version_id = await published_set(database, await user_of(database, "admin@test.com"), "general")

    assert [s["key"] for s in (await admin.get("/sop-sets")).json()] == ["general"]
    versions = await admin.get(f"/sop-sets/{set_id}/versions")
    assert [(v["version"], v["status"]) for v in versions.json()] == [(1, "published")]
    steps = await admin.get(f"/sop-sets/{set_id}/versions/{version_id}/steps")
    assert [s["title"] for s in steps.json()] == ["One", "Two", "Three"] and steps.json()[0]["evidence_required"]

    assert (await eng.get("/sop-sets")).status_code == 403
    assert (await eng.get(f"/sop-sets/{set_id}/versions")).status_code == 403
    assert (await eng.get(f"/sop-sets/{set_id}/versions/{version_id}/steps")).status_code == 403
    assert (await eng.post(f"/projects/{project}/checklists", json=GENERAL)).status_code == 403
    assert (await eng.get(f"/projects/{project}/checklist")).json()["steps"] == []
    assert (await admin.post(f"/projects/{project}/checklists", json=GENERAL)).status_code == 201
    assert (await make_client().get("/sop-sets")).status_code == 401


# the copy into a project


async def test_generating_a_checklist_copies_the_published_steps_and_links_the_sop_ids(
    make_client: Clients, database: Database
) -> None:
    await make_user(database, "admin@test.com", "admin")
    admin = await signed_in(make_client, "admin@test.com")
    admin_user = await user_of(database, "admin@test.com")
    project = await create_project(admin, "PRJ-2026-0001", "Acme Ltd")
    async with database.sessions() as session, session.begin():
        made = await sop.create_set(session, admin_user, key="g", name="G", module_type=None, work_type="new")
        draft = await sop.create_draft(session, admin_user, made.id)
        await sop.add_step(session, admin_user, draft.id, phase="installation", title="One")
        await sop.add_step(
            session, admin_user, draft.id, phase="installation", title="Two", evidence_hint="Photo of the rack"
        )
        await sop.add_step(session, admin_user, draft.id, phase="configuration", title="Three", evidence_required=False)
        await sop.publish(session, admin_user, draft.id)
        sop_ids = [s.id for s in await sop.steps_of(session, draft.id)]
        version_id = draft.id

    body = {"module_type": "backup", "work_type": "new"}  # no backup set, so the general one is used
    generated = await admin.post(f"/projects/{project}/checklists", json=body)
    assert generated.status_code == 201
    assert generated.json()["steps"] == 3 and generated.json()["status"] == "draft"
    steps = (await admin.get(f"/projects/{project}/checklist")).json()["steps"]
    assert [(s["phase"], s["title"], s["position"], s["state"]) for s in steps] == [
        ("installation", "One", 1, "pending"),
        ("installation", "Two", 2, "pending"),
        ("configuration", "Three", 1, "pending"),
    ]
    assert [s["evidence_required"] for s in steps] == [True, True, False]
    assert steps[1]["evidence_hint"] == "Photo of the rack"
    assert all(s["sop_version_id"] == str(version_id) for s in steps)
    assert [s["sop_step_id"] for s in steps] == [str(i) for i in sop_ids]
    assert not {s["id"] for s in steps} & {str(i) for i in sop_ids}  # new ids
    assert [s["locked"] for s in steps] == [False, True, True]  # strict order still applies

    async with database.sessions() as session:
        entry = (await session.execute(select(AuditLog).where(AuditLog.action == "checklist_generated"))).scalar_one()
        details = entry.details or {}
        assert entry.subject_id == project and details["steps"] == 3 and details["sopVersion"] == 1


async def test_a_project_that_already_has_steps_is_refused_and_nothing_changes(
    make_client: Clients, database: Database
) -> None:
    await make_user(database, "admin@test.com", "admin")
    admin = await signed_in(make_client, "admin@test.com")
    await published_set(database, await user_of(database, "admin@test.com"), "general", titles=("One", "Two"))
    project = await create_project(admin, "PRJ-2026-0001", "Acme Ltd")
    assert (await admin.post(f"/projects/{project}/checklists", json=GENERAL)).status_code == 201
    again = await admin.post(f"/projects/{project}/checklists", json=GENERAL)
    assert again.status_code == 409 and again.json()["code"] == "checklist_exists"
    assert len((await admin.get(f"/projects/{project}/checklist")).json()["steps"]) == 2

    manual = await create_project(admin, "PRJ-2026-0002", "Beta Ltd")
    own = await published_checklist(database, manual)
    created = await admin.post(
        f"/projects/{manual}/checklists/{own}/steps", json={"phase": "installation", "title": "Manual"}
    )
    assert created.status_code == 201
    assert (await admin.post(f"/projects/{manual}/checklists", json=GENERAL)).status_code == 409
    only = (await admin.get(f"/projects/{manual}/checklist")).json()["steps"]
    assert [s["title"] for s in only] == ["Manual"]
    assert only[0]["sop_step_id"] is None and only[0]["sop_version_id"] is None  # manual steps stay unlinked
    assert only[0]["evidence_required"] is True  # and need evidence like every step


async def test_no_matching_published_set_is_a_clear_error(make_client: Clients, database: Database) -> None:
    await make_user(database, "admin@test.com", "admin")
    admin = await signed_in(make_client, "admin@test.com")
    project = await create_project(admin, "PRJ-2026-0001", "Acme Ltd")
    missing = await admin.post(f"/projects/{project}/checklists", json=GENERAL)
    assert missing.status_code == 404 and missing.json()["code"] == "sop_not_found"
    bad = await admin.post(f"/projects/{project}/checklists", json={"module_type": None, "work_type": "later"})
    assert bad.status_code == 422
    assert (await admin.get(f"/projects/{project}/checklist")).json()["steps"] == []


async def test_later_sop_edits_and_new_versions_never_change_a_generated_checklist(
    make_client: Clients, database: Database
) -> None:
    await make_user(database, "admin@test.com", "admin")
    admin = await signed_in(make_client, "admin@test.com")
    admin_user = await user_of(database, "admin@test.com")
    project = await create_project(admin, "PRJ-2026-0001", "Acme Ltd")
    set_id, _ = await published_set(database, admin_user, "general", titles=("One", "Two"))
    assert (await admin.post(f"/projects/{project}/checklists", json=GENERAL)).status_code == 201
    before = (await admin.get(f"/projects/{project}/checklist")).json()["steps"]

    async with database.sessions() as session, session.begin():  # a new draft with other steps, edited, published
        draft = await sop.create_draft(session, admin_user, set_id)
        added = await sop.add_step(session, admin_user, draft.id, phase="installation", title="Brand new step")
        await sop.edit_step(session, admin_user, draft.id, added.id, {"title": "Renamed", "evidence_required": False})
        await sop.publish(session, admin_user, draft.id)

    assert (await admin.get(f"/projects/{project}/checklist")).json()["steps"] == before
    async with database.sessions() as session:
        assert (await session.execute(select(func.count()).select_from(ChecklistStep))).scalar_one() == 2
    other = await create_project(admin, "PRJ-2026-0002", "Beta Ltd")  # a new project gets the new version
    assert (await admin.post(f"/projects/{other}/checklists", json=GENERAL)).status_code == 201
    fresh = (await admin.get(f"/projects/{other}/checklist")).json()["steps"]
    assert [(s["title"], s["evidence_required"]) for s in fresh] == [("Renamed", False)]


@pytest.mark.parametrize("status", ["on_hold", "cancelled", "closed"])
async def test_a_checklist_cannot_be_generated_for_a_project_that_is_not_in_progress(
    make_client: Clients, database: Database, status: str
) -> None:
    await make_user(database, "admin@test.com", "admin")
    admin = await signed_in(make_client, "admin@test.com")
    await published_set(database, await user_of(database, "admin@test.com"), "general")
    project = await create_project(admin, "PRJ-2026-0001", "Acme Ltd")
    async with database.sessions() as session, session.begin():
        await session.execute(update(Project).where(Project.id == uuid.UUID(project)).values(status=status))
    refused = await admin.post(f"/projects/{project}/checklists", json=GENERAL)
    assert refused.status_code == 409 and refused.json()["code"] == "project_locked"
    assert refused.json()["message"] == "This project is not in progress, so it cannot be changed."
    assert (await admin.get(f"/projects/{project}/checklist")).json()["steps"] == []  # reading still works


# evidence_required


async def test_a_step_that_needs_no_evidence_completes_without_a_file(make_client: Clients, database: Database) -> None:
    await make_user(database, "admin@test.com", "admin")
    await make_user(database, "eng@test.com", "engineer")
    admin = await signed_in(make_client, "admin@test.com")
    eng = await signed_in(make_client, "eng@test.com")
    admin_user = await user_of(database, "admin@test.com")
    project = await create_project(admin, "PRJ-2026-0001", "Acme Ltd")
    eng_id = next(u["id"] for u in (await admin.get("/users")).json() if u["email"] == "eng@test.com")
    assert (await admin.put(f"/projects/{project}/assignments", json={"engineer_ids": [eng_id]})).status_code == 200
    async with database.sessions() as session, session.begin():
        made = await sop.create_set(session, admin_user, key="mixed", name="Mixed", module_type=None, work_type="new")
        draft = await sop.create_draft(session, admin_user, made.id)
        await sop.add_step(session, admin_user, draft.id, phase="installation", title="Needs a file")
        await sop.add_step(
            session, admin_user, draft.id, phase="installation", title="No file needed", evidence_required=False
        )
        await sop.publish(session, admin_user, draft.id)
    generated = await admin.post(f"/projects/{project}/checklists", json=GENERAL)
    assert generated.status_code == 201
    published = await admin.post(f"/projects/{project}/checklists/{generated.json()['id']}/publish")
    assert published.status_code == 204  # engineers act on published checklists only
    steps = (await eng.get(f"/projects/{project}/checklist")).json()["steps"]
    first, second = steps[0]["id"], steps[1]["id"]

    def url(step: str, tail: str) -> str:
        return f"/projects/{project}/checklist/steps/{step}/{tail}"

    assert (await eng.post(url(first, "complete"))).status_code == 204  # marked done, awaiting evidence
    blocked = await eng.post(url(first, "complete"))
    assert blocked.status_code == 409 and blocked.json()["code"] == "evidence_required"
    assert (await eng.post(url(first, "evidence"), json={"name": "p.png", "content": b64(PNG)})).status_code == 204
    assert (await eng.post(url(first, "complete"))).status_code == 204

    assert (await eng.post(url(second, "complete"))).status_code == 204
    assert (await eng.post(url(second, "complete"))).status_code == 204  # finished with no file
    done = (await eng.get(f"/projects/{project}/checklist")).json()["steps"]
    assert [s["state"] for s in done] == ["complete", "complete"] and done[1]["evidence"] == []


# the seed script


def _seed_module() -> Any:
    spec = importlib.util.spec_from_file_location("seed_sop", Path(BACKEND) / "scripts" / "seed_sop.py")
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


async def test_the_seed_script_loads_the_general_set_once_and_can_run_again(database: Database) -> None:
    module = _seed_module()
    definition = module.load_definition(Path(BACKEND) / "scripts" / "data" / module.DEFAULT_FILES[0])
    async with database.sessions() as session, session.begin():
        assert await module.seed_set(session, definition) is True
    async with database.sessions() as session, session.begin():
        assert await module.seed_set(session, definition) is False

    async with database.sessions() as session:
        sets = list((await session.execute(select(SopSet))).scalars())
        assert [(s.key, s.name, s.module_type, s.work_type) for s in sets] == [
            ("general-installation", "General installation", None, "new")
        ]
        versions = list((await session.execute(select(SopVersion))).scalars())
        assert [(v.version, v.status) for v in versions] == [(1, "published")] and versions[0].published_at
        steps = await sop.steps_of(session, versions[0].id)
        assert [(s.position, s.title) for s in steps] == list(enumerate(definition["steps"], start=1))
        assert len(steps) == 12 and steps[0].title == "Site readiness check (power, rack, cooling, network)"
        assert steps[-1].title == "Rights assign"
        assert {s.phase for s in steps} == {"installation"} and all(s.evidence_required for s in steps)
        assert (await session.execute(select(func.count()).select_from(SopStep))).scalar_one() == 12
        resolved = await sop.resolve(session, "anything", "new")
        assert resolved is not None and resolved.sop_set.key == "general-installation"


# the server set

SERVER_FILE = "sop_server_new.json"
EXPECTED_PARAMS = {
    6: {
        "evidence_slots": ["System / BIOS screenshot", "RAID screenshot", "RPS photo"],
        "slots": [
            {"key": "components", "label": "Components initialization check"},
            {"key": "raid", "label": "RAID"},
            {"key": "rps", "label": "RPS (Redundant Power Supply)"},
        ],
    },
    10: {
        "sub_points": [
            "Motherboard driver update: network card, display driver, host controller, host storage",
            "Windows update",
        ],
        "title_aliases": [
            "Drivers update, then Windows update (motherboard driver: network card, display driver, host controller, "
            "host storage)"
        ],
    },
    13: {
        "fields": ["server_name"],
        "default_template": "{customer_name} Server",
        "editable": True,
        "required_fields": ["server_name"],
    },
    18: {
        "sub_points": [
            "Network load balancing",
            "Windows Backup",
            "Windows file services",
            "RDP, only if the customer requires it",
        ],
        "title_aliases": [
            "Select features (Network load balancing, Windows Backup, Windows file services; RDP if required)"
        ],
    },
    25: {"lookup_table": "domain", "lookup": {"table": "domain", "view": "departments"}},
    26: {"lookup_table": "domain", "lookup": {"table": "domain", "view": "users"}},
    27: {"lookup_table": "domain", "lookup": {"table": "domain", "view": "groups"}},
    28: {"lookup_table": "domain", "lookup": {"table": "domain", "view": "folders"}},
    29: {"lookup_table": "domain", "lookup": {"table": "domain", "view": "rights"}},
    30: {"lookup": {"table": "domain", "view": "policies"}},
}
EXPECTED_PARAMS |= {n: {"when": {"option": "hyper_v"}} for n in (17, 31, 32, 33, 34, 35)}


async def _seed_all(database: Database) -> Any:
    module = _seed_module()
    definitions = [module.load_definition(Path(BACKEND) / "scripts" / "data" / n) for n in module.DEFAULT_FILES]
    async with database.sessions() as session, session.begin():
        return [await module.seed_set(session, d) for d in definitions]


async def test_the_seed_loads_the_server_set_with_its_phases_and_params(database: Database) -> None:
    assert await _seed_all(database) == [True] * 6
    async with database.sessions() as session:
        server = (await session.execute(select(SopSet).where(SopSet.key == "server-installation-new"))).scalar_one()
        assert (server.key, server.work_type) == ("server-installation-new", "new")
        version = (await session.execute(select(SopVersion).where(SopVersion.sop_set_id == server.id))).scalar_one()
        assert (version.version, version.status) == (5, "published")
        steps = await sop.steps_of(session, version.id)
    assert len(steps) == 41
    assert [s.phase for s in steps] == ["installation"] * 10 + ["configuration"] * 31
    assert [s.position for s in steps] == list(range(1, 11)) + list(range(1, 32))  # 1..n inside each phase
    assert steps[0].title == "Unbox" and steps[5].title.startswith("All components initialization check")
    assert steps[9].title == "Drivers update"
    assert steps[10].title == "Define network connectivity" and steps[40].title == "Data transfer (server ready)"
    assert all(s.evidence_required and s.evidence_hint for s in steps)
    assert {n: s.params for n, s in enumerate(steps, start=1) if s.params} == EXPECTED_PARAMS


async def test_seeding_twice_changes_nothing(database: Database) -> None:
    assert await _seed_all(database) == [True] * 6
    async with database.sessions() as session:
        before = (await session.execute(select(func.count()).select_from(SopStep))).scalar_one()
    assert await _seed_all(database) == [False] * 6
    async with database.sessions() as session:
        assert (
            (await session.execute(select(func.count()).select_from(SopStep))).scalar_one() == before == 159
        )  # 12 general, 41 server, 44 reconfiguration, 23 FortiGate, 24 Sophos, 15 NAS
        assert (await session.execute(select(func.count()).select_from(SopSet))).scalar_one() == 6
        assert (await session.execute(select(func.count()).select_from(SopVersion))).scalar_one() == 6


async def test_the_sop_api_returns_the_params_and_a_server_checklist_copies_every_unconditional_step(
    make_client: Clients, database: Database
) -> None:
    await make_user(database, "admin@test.com", "admin")
    admin = await signed_in(make_client, "admin@test.com")
    project = await create_project(admin, "PRJ-2026-0001", "Acme Ltd")
    await _seed_all(database)
    sets = {s["key"]: s for s in (await admin.get("/sop-sets")).json()}
    server_id = sets["server-installation-new"]["id"]
    version_id = (await admin.get(f"/sop-sets/{server_id}/versions")).json()[0]["id"]
    api_steps = (await admin.get(f"/sop-sets/{server_id}/versions/{version_id}/steps")).json()
    assert {n: s["params"] for n, s in enumerate(api_steps, start=1) if s["params"]} == EXPECTED_PARAMS

    generated = await admin.post(f"/projects/{project}/checklists", json={"module_type": "server", "work_type": "new"})
    assert generated.status_code == 201 and generated.json()["steps"] == 35
    steps = (await admin.get(f"/projects/{project}/checklist")).json()["steps"]
    assert len(steps) == 35
    api_steps = [s for s in api_steps if "when" not in s["params"]]
    assert [s["title"] for s in steps] == [s["title"] for s in api_steps]
    assert [s["phase"] for s in steps] == ["installation"] * 10 + ["configuration"] * 25
    assert all(s["evidence_required"] and s["evidence_hint"] and s["state"] == "pending" for s in steps)
    assert [s["sop_step_id"] for s in steps] == [s["id"] for s in api_steps]


async def test_other_module_types_still_get_the_general_12_step_set(make_client: Clients, database: Database) -> None:
    await make_user(database, "admin@test.com", "admin")
    admin = await signed_in(make_client, "admin@test.com")
    project = await create_project(admin, "PRJ-2026-0001", "Acme Ltd")
    await _seed_all(database)
    generated = await admin.post(f"/projects/{project}/checklists", json={"module_type": "backup", "work_type": "new"})
    assert generated.status_code == 201 and generated.json()["steps"] == 12
    steps = (await admin.get(f"/projects/{project}/checklist")).json()["steps"]
    assert steps[0]["title"] == "Site readiness check (power, rack, cooling, network)"
    assert {s["phase"] for s in steps} == {"installation"}
    async with database.sessions() as session:
        resolved = await sop.resolve(session, "backup", "new")
        assert resolved is not None and resolved.sop_set.key == "general-installation"

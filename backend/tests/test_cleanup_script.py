"""The local clean-up script for test projects (scripts/cleanup_test_projects.py), run against a scratch database.
Every record is invented: the customer is XXXXXX."""

import importlib.util
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import func, select

from app.db import Database
from app.models import (
    AuditLog,
    ChecklistComment,
    ChecklistEvidence,
    ChecklistStep,
    Customer,
    Notification,
    Project,
    ProjectAssignment,
    ProjectChecklist,
    ProjectLookup,
    ProjectRecord,
    Site,
    StoredFile,
    User,
)

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "cleanup_test_projects.py"
ANSWERS = {"unstable": True, "what_you_see": "invented secret wording"}
NAME = "XXXXXX Limited"


def load() -> Any:
    spec = importlib.util.spec_from_file_location("cleanup_test_projects", SCRIPT)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


cleanup = load()


def url_of(database: Database) -> str:
    return database.engine.url.render_as_string(hide_password=False)


class Said:
    def __init__(self) -> None:
        self.lines: list[str] = []

    def __call__(self, line: str) -> None:
        self.lines.append(line)

    @property
    def text(self) -> str:
        return "\n".join(self.lines)


TABLES = (
    Project,
    Customer,
    Site,
    ProjectRecord,
    StoredFile,
    ProjectLookup,
    ProjectChecklist,
    ChecklistStep,
    ChecklistEvidence,
    ChecklistComment,
    ProjectAssignment,
    Notification,
    AuditLog,
)


async def sizes(database: Database) -> dict[str, int]:
    async with database.sessions() as session:
        return {t.__name__: int(await session.scalar(select(func.count()).select_from(t)) or 0) for t in TABLES}


async def make_user(database: Database) -> uuid.UUID:
    async with database.sessions() as session, session.begin():
        user = User(full_name="Engineer 01", email=f"{uuid.uuid4().hex[:8]}@example.invalid", role="engineer")
        session.add(user)
    return user.id


async def make_customer(database: Database, number: str) -> uuid.UUID:
    async with database.sessions() as session, session.begin():
        key = uuid.uuid4()
        session.add(Customer(id=key, number=number, name=NAME, created_at=datetime.now(UTC), data={"name": NAME}))
        session.add(Site(id=uuid.uuid4(), customer_id=key, name="Main site", created_at=datetime.now(UTC), data={}))
    return key


async def make_project(database: Database, number: str, customer: uuid.UUID, engineer: uuid.UUID) -> uuid.UUID:
    """A project with one of everything the script has to remove, including reconfiguration answers."""
    pid = uuid.uuid4()
    async with database.sessions() as session, session.begin():
        session.add(
            Project(
                id=pid,
                number=number,
                customer_id=customer,
                status="in_progress",
                created_at=datetime.now(UTC),
                data={"entryPath": "restructuring"},
            )
        )
        await session.flush()
        for store in ("documents", "lines", "modules", "entitlements"):
            rid = uuid.uuid4().hex
            session.add(ProjectRecord(store=store, id=rid, project_id=pid, data={"id": rid, "projectId": str(pid)}))
        files = [uuid.uuid4() for _ in range(3)]  # a document, a piece of evidence and a lookup sheet
        for fid in files:
            session.add(
                StoredFile(
                    id=fid,
                    project_id=pid,
                    name="a.pdf",
                    media_type="application/pdf",
                    size=3,
                    sha256="0",
                    content=b"abc",
                )
            )
        await session.flush()
        checklist = ProjectChecklist(id=uuid.uuid4(), project_id=pid, module_type="server", work_type="existing")
        session.add(checklist)
        await session.flush()
        step = ChecklistStep(
            id=uuid.uuid4(),
            project_id=pid,
            checklist_id=checklist.id,
            phase="configuration",
            position=1,
            title="Server condition",
            answers=ANSWERS,
            step_key="condition",
        )
        session.add(step)
        await session.flush()
        session.add(ChecklistEvidence(step_id=step.id, project_id=pid, file_id=files[1], uploaded_by=engineer))
        session.add(ChecklistComment(step_id=step.id, project_id=pid, author_id=engineer, body="invented"))
        session.add(
            ProjectLookup(project_id=pid, version=1, file_id=files[2], parsed={}, warnings=[], uploaded_by=engineer)
        )
        session.add(ProjectAssignment(project_id=pid, engineer_id=engineer, assigned_by=engineer))
        session.add(Notification(user_id=engineer, type="assigned", title="t", message="m", project_id=pid))
    return pid


async def world(database: Database) -> tuple[uuid.UUID, uuid.UUID, uuid.UUID]:
    """Two projects of one customer, a third of another customer; returns the three project ids."""
    engineer = await make_user(database)
    shared = await make_customer(database, "CUS-0001")
    alone = await make_customer(database, "CUS-0002")
    return (
        await make_project(database, "PRJ-2627-0001", shared, engineer),
        await make_project(database, "PRJ-2627-0002", shared, engineer),
        await make_project(database, "PRJ-2627-0003", alone, engineer),
    )


WITH_PROJECT: tuple[Any, ...] = (
    ProjectRecord,
    StoredFile,
    ProjectLookup,
    ProjectChecklist,
    ChecklistStep,
    ChecklistEvidence,
    ChecklistComment,
    ProjectAssignment,
    Notification,
)


async def rows_of(session: Any, model: Any, project: uuid.UUID) -> int:
    return int(await session.scalar(select(func.count()).select_from(model).where(model.project_id == project)) or 0)


async def numbers(database: Database) -> list[str]:
    async with database.sessions() as session:
        return list((await session.scalars(select(Project.number).order_by(Project.number))).all())


async def go(database: Database, **options: Any) -> tuple[int, Said]:
    said = Said()
    code = await cleanup.run(url_of(database), "development", say=said, **options)
    return code, said


async def test_a_dry_run_lists_every_project_and_deletes_nothing(database: Database) -> None:
    await world(database)
    before = await sizes(database)
    code, said = await go(database)
    assert code == 0
    assert said.lines[0] == "Take a database backup before --confirm."
    # "Mixed": each project has a whole-project checklist for an existing setup and a module that says nothing
    for number in ("PRJ-2627-0001", "PRJ-2627-0002", "PRJ-2627-0003", "CUS-0001", "CUS-0002", "Mixed"):
        assert number in said.text
    assert NAME not in said.text and "XXXXXX" not in said.text  # the customer is only ever a number
    assert "Dry run: nothing was deleted" in said.text
    assert await sizes(database) == before

    # a delete list without --confirm only shows the plan
    code, said = await go(database, delete_numbers="PRJ-2627-0001")
    assert code == 0 and "Nothing was deleted. Add --confirm" in said.text and "steps with saved answers" in said.text
    assert await sizes(database) == before


async def test_deleting_one_project_removes_all_of_it_and_leaves_the_others_alone(database: Database) -> None:
    first, second, third = await world(database)
    before = await sizes(database)
    code, said = await go(database, delete_numbers="prj-2627-0001", confirm=True)
    assert code == 0, said.text
    assert "Remaining projects (2): PRJ-2627-0002, PRJ-2627-0003" in said.text
    assert await numbers(database) == ["PRJ-2627-0002", "PRJ-2627-0003"]

    async with database.sessions() as session:

        async def of(project: uuid.UUID) -> dict[str, int]:
            return {m.__name__: await rows_of(session, m, project) for m in WITH_PROJECT}

        assert set((await of(first)).values()) == {0}
        # the files are gone, and so are the answers of the checklist step
        assert await session.scalar(select(func.count()).select_from(StoredFile)) == 6
        assert (
            await session.scalar(select(func.count()).select_from(ChecklistStep).where(ChecklistStep.answers != {}))
            == 2
        )
        for pid in (second, third):  # the others are untouched
            assert await of(pid) == {
                "ProjectRecord": 4,
                "StoredFile": 3,
                "ProjectLookup": 1,
                "ProjectChecklist": 1,
                "ChecklistStep": 1,
                "ChecklistEvidence": 1,
                "ChecklistComment": 1,
                "ProjectAssignment": 1,
                "Notification": 1,
            }
    after = await sizes(database)
    assert after["Project"] == before["Project"] - 1 and after["ProjectRecord"] == before["ProjectRecord"] - 4
    assert after["Customer"] == before["Customer"]  # customers stay unless asked


async def test_the_audit_log_is_kept_and_gets_one_entry_per_deleted_project_without_customer_text(
    database: Database,
) -> None:
    await world(database)
    before = (await sizes(database))["AuditLog"]
    code, _ = await go(database, delete_numbers="PRJ-2627-0001,PRJ-2627-0003", confirm=True)
    assert code == 0
    async with database.sessions() as session:
        rows = (await session.scalars(select(AuditLog).order_by(AuditLog.at))).all()
    assert len(rows) == before + 2
    new = [r for r in rows if r.action == "project_deleted_by_cleanup"]
    assert sorted(r.subject_label or "" for r in new) == ["PRJ-2627-0001", "PRJ-2627-0003"]
    assert all(r.actor_label == "cleanup script" and r.actor_id is None and r.at for r in new)
    assert NAME not in repr([(r.details, r.subject_label, r.reason) for r in new])


async def test_it_is_all_or_nothing(database: Database, monkeypatch: pytest.MonkeyPatch) -> None:
    await world(database)
    before = await sizes(database)
    real = cleanup.write_audit
    calls = 0

    async def failing(*args: Any, **kwargs: Any) -> None:
        nonlocal calls
        calls += 1
        if calls == 2:  # the second project fails after the first was fully deleted
            raise RuntimeError("boom")
        await real(*args, **kwargs)

    monkeypatch.setattr(cleanup, "write_audit", failing)
    with pytest.raises(RuntimeError):
        await go(database, delete_numbers="PRJ-2627-0001,PRJ-2627-0003", confirm=True)
    assert await sizes(database) == before
    assert await numbers(database) == ["PRJ-2627-0001", "PRJ-2627-0002", "PRJ-2627-0003"]


@pytest.mark.parametrize("listed", ["PRJ-2627-0001,PRJ-9999-0001,PRJ-0000-0000", "", " , ,"])
async def test_an_unknown_number_or_an_empty_list_is_refused_and_nothing_is_deleted(
    database: Database, listed: str
) -> None:
    await world(database)
    before = await sizes(database)
    code, said = await go(database, delete_numbers=listed, confirm=True)
    assert code == 2 and said.lines[0] == "Take a database backup before --confirm."
    if listed.strip(" ,"):
        assert "PRJ-9999-0001, PRJ-0000-0000" in said.text and "PRJ-2627-0001," not in said.text.split("exist:")[1]
    assert await sizes(database) == before


async def test_it_refuses_a_database_that_is_not_the_local_development_one(database: Database) -> None:
    await world(database)
    before = await sizes(database)
    for environment, url in (
        ("production", url_of(database)),
        ("staging", url_of(database)),
        ("development", "postgresql+asyncpg://u:p@db.example.invalid:5432/projectone"),
    ):
        said = Said()
        code = await cleanup.run(url, environment, delete_numbers="PRJ-2627-0001", confirm=True, say=said)
        assert code == 2 and "Refused" in said.text and said.lines[0] == "Take a database backup before --confirm."
    assert cleanup.local_problem("postgresql+asyncpg://u:p@postgres:5432/projectone", "development") is None
    assert cleanup.local_problem("postgresql+asyncpg://u:p@localhost:9667/projectone", "development") is None
    assert await sizes(database) == before


async def test_a_customer_is_deleted_only_with_the_flag_and_only_when_no_other_project_uses_it(
    database: Database,
) -> None:
    await world(database)
    # CUS-0001 is shared with a project that stays; CUS-0002 is used by the deleted project only
    code, said = await go(database, delete_numbers="PRJ-2627-0001,PRJ-2627-0003", confirm=True, delete_customers=True)
    assert code == 0, said.text
    assert "customer CUS-0001 is kept: another project uses it" in said.text
    async with database.sessions() as session:
        assert sorted((await session.scalars(select(Customer.number))).all()) == ["CUS-0001"]
        assert (
            await session.scalar(select(func.count()).select_from(Site)) == 1
        )  # the gone customer's site went with it
        audit = (await session.scalars(select(AuditLog).where(AuditLog.action == "customer_deleted_by_cleanup"))).all()
    assert [a.subject_label for a in audit] == ["CUS-0002"]

    # without the flag a customer with no project left is still kept
    code, _ = await go(database, delete_numbers="PRJ-2627-0002", confirm=True)
    assert code == 0 and await numbers(database) == []
    async with database.sessions() as session:
        assert (await session.scalars(select(Customer.number))).all() == ["CUS-0001"]

    # with the flag, once nothing uses it
    await make_project(database, "PRJ-2627-0004", (await _customer_id(database, "CUS-0001")), await make_user(database))
    code, _ = await go(database, delete_numbers="PRJ-2627-0004", confirm=True, delete_customers=True)
    assert code == 0
    async with database.sessions() as session:
        assert (await session.scalars(select(Customer.number))).all() == []


async def _customer_id(database: Database, number: str) -> uuid.UUID:
    async with database.sessions() as session:
        found = await session.scalar(select(Customer.id).where(Customer.number == number))
    assert found is not None
    return found


async def test_the_reconfiguration_answers_go_with_the_project(database: Database) -> None:
    first, _, _ = await world(database)
    async with database.sessions() as session:
        saved = (await session.scalars(select(ChecklistStep).where(ChecklistStep.project_id == first))).all()
    assert [s.answers for s in saved] == [ANSWERS]
    _, said = await go(database, delete_numbers="PRJ-2627-0001", confirm=True)
    assert "steps with saved answers" in said.text
    async with database.sessions() as session:
        assert (
            await session.scalars(select(ChecklistStep.answers).where(ChecklistStep.project_id == first))
        ).all() == []


async def test_the_flags_that_need_a_delete_list_are_refused_without_one(database: Database) -> None:
    await world(database)
    before = await sizes(database)
    code, said = await go(database, confirm=True)
    assert code == 2 and "Refused" in said.text
    assert await sizes(database) == before


def test_the_list_of_numbers_is_cleaned() -> None:
    assert cleanup.parse_numbers(" prj-2627-0001, PRJ-2627-0001 ,,prj-2627-0002 ") == ["PRJ-2627-0001", "PRJ-2627-0002"]

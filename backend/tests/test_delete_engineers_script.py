"""The local script that deletes dummy engineer accounts (scripts/delete_dummy_engineers.py), run against a scratch
database. Every account and record is invented."""

import importlib.util
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import func, select, text

from app.db import Database
from app.models import (
    AuditLog,
    ChecklistComment,
    ChecklistEvidence,
    ChecklistStep,
    Customer,
    LoginAttempt,
    Notification,
    Project,
    ProjectAssignment,
    ProjectChecklist,
    StoredFile,
    User,
    UserSession,
)
from app.services.accounts import DEV_ENGINEER_COUNT
from app.services.seed import seed_roles

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"


def load(name: str) -> Any:
    spec = importlib.util.spec_from_file_location(name, SCRIPTS / f"{name}.py")
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


script = load("delete_dummy_engineers")

ADMIN, KEPT, GONE, IDLE = "admin@test.com", "engineer01@test.com", "engineer03@test.com", "engineer04@test.com"
TABLES = (
    User,
    UserSession,
    LoginAttempt,
    Notification,
    ProjectAssignment,
    ProjectChecklist,
    ChecklistStep,
    ChecklistEvidence,
    ChecklistComment,
    StoredFile,
    AuditLog,
)


def url_of(database: Database) -> str:
    return database.engine.url.render_as_string(hide_password=False)


class Said:
    def __init__(self, answer: str = "DELETE") -> None:
        self.lines: list[str] = []
        self.answer, self.asked = answer, 0

    def __call__(self, line: str) -> None:
        self.lines.append(line)

    def ask(self, _: str) -> str:
        self.asked += 1
        return self.answer

    @property
    def text(self) -> str:
        return "\n".join(self.lines)


async def delete(database: Database, *emails: str, said: Said | None = None, **options: Any) -> tuple[int, Said]:
    said = said or Said()
    code = await script.run(url_of(database), "development", list(emails), say=said, ask=said.ask, **options)
    return code, said


async def rows(database: Database) -> dict[str, list[str]]:
    """Every row of every table the script could touch, to show that nothing at all changed."""
    async with database.sessions() as session:
        out = {}
        for table in TABLES:
            name = table.__tablename__
            found = await session.execute(text(f"SELECT t::text FROM {name} t ORDER BY 1"))  # noqa: S608
            out[name] = list(found.scalars())
        return out


async def people(database: Database, *, admin_active: bool = True) -> dict[str, uuid.UUID]:
    async with database.sessions() as session, session.begin():
        await seed_roles(session)
        users = [
            User(full_name="Admin", email=ADMIN, role="admin", is_active=admin_active, password_hash="secret-hash"),
            User(full_name="Engineer 01", email=KEPT, role="engineer", password_hash="secret-hash"),
            User(full_name="Engineer 03", email=GONE, role="engineer", password_hash="secret-hash"),
            User(full_name="Engineer 04", email=IDLE, role="engineer", password_hash="secret-hash"),
        ]
        session.add_all(users)
        await session.flush()
        now = datetime.now(UTC)
        for user in users:
            session.add(UserSession(id=uuid.uuid4().hex, user_id=user.id, last_seen_at=now, expires_at=now))
            session.add(LoginAttempt(email=user.email, ip="127.0.0.1", succeeded=True))
            session.add(Notification(user_id=user.id, type="t", title="Invented", message="Invented"))
        return {u.email: u.id for u in users}


async def work(database: Database, ids: dict[str, uuid.UUID]) -> dict[str, uuid.UUID]:
    """A project with work of the engineer to delete mixed with work of the one who stays."""
    admin, kept, gone = ids[ADMIN], ids[KEPT], ids[GONE]
    now = datetime.now(UTC)
    project, checklist = uuid.uuid4(), uuid.uuid4()
    steps = {name: uuid.uuid4() for name in ("mine", "shared", "theirs", "added", "added_used", "skipped")}
    async with database.sessions() as session, session.begin():
        customer = uuid.uuid4()
        session.add(Customer(id=customer, number="C-1", name="Invented Co", created_at=now, data={}))
        session.add(
            Project(
                id=project,
                number="PRJ-2026-0001",
                customer_id=customer,
                status="in_progress",
                created_at=now,
                data={},
            )
        )
        await session.flush()
        session.add(
            ProjectChecklist(id=checklist, project_id=project, work_type="new", status="published", created_by=admin)
        )
        await session.flush()
        for position, (name, key) in enumerate(steps.items(), start=1):
            values: dict[str, Any] = {
                "id": key,
                "project_id": project,
                "checklist_id": checklist,
                "phase": "installation",
                "position": position,
                "title": name,
            }
            if name in ("mine", "shared", "theirs"):
                by = gone if name == "mine" else kept
                values |= {"state": "complete", "done": True, "completed_at": now, "completed_by": by}
            if name in ("added", "added_used"):
                values |= {"added_by": gone, "added_at": now, "add_reason": "Invented reason here"}
            if name == "skipped":
                values |= {"state": "complete", "done": True, "skipped_at": now, "skipped_by": gone}
                values |= {"skip_reason": "Invented reason here"}
            session.add(ChecklistStep(**values))
        await session.flush()
        for step, who in (("mine", gone), ("shared", gone), ("theirs", kept), ("added_used", kept)):
            file = uuid.uuid4()
            session.add(
                StoredFile(
                    id=file, project_id=project, name="a.png", media_type="image/png", size=1, sha256="x", content=b"x"
                )
            )
            await session.flush()
            session.add(ChecklistEvidence(step_id=steps[step], project_id=project, file_id=file, uploaded_by=who))
        session.add(ChecklistComment(step_id=steps["theirs"], project_id=project, author_id=gone, body="Invented"))
        session.add(ChecklistComment(step_id=steps["theirs"], project_id=project, author_id=kept, body="Invented"))
        session.add(ProjectAssignment(project_id=project, engineer_id=gone, assigned_by=admin))
        # the engineer who stays handed the project over to the one being deleted
        session.add(
            ProjectAssignment(
                project_id=project,
                engineer_id=kept,
                assigned_by=admin,
                assigned_at=now - timedelta(days=1),
                removed_at=now,
                removed_by=admin,
                handed_over_to=gone,
            )
        )
    return steps


async def test_a_dry_run_changes_nothing_and_prints_counts_but_no_hash(database: Database) -> None:
    ids = await people(database)
    await work(database, ids)
    before = await rows(database)

    code, said = await delete(database, GONE, IDLE)

    assert code == 0 and said.asked == 0
    assert await rows(database) == before
    print(said.text)
    assert "Engineer 03  (engineer, engineer03@test.com)" in said.text
    assert "PROJECT DATA AFFECTED: 1 project(s), 6 step(s)." in said.text
    assert "Dry run: nothing was changed." in said.text
    assert "secret-hash" not in said.text and "Invented" not in said.text


@pytest.mark.parametrize("answer", ["", "delete", "yes", "DELETE "])
async def test_a_wrong_or_missing_confirmation_changes_nothing(database: Database, answer: str) -> None:
    await people(database)
    before = await rows(database)

    code, said = await delete(database, IDLE, said=Said(answer), apply=True)

    assert code == 1 and said.asked == 1
    assert await rows(database) == before


async def test_no_input_at_all_changes_nothing(database: Database) -> None:
    await people(database)
    before = await rows(database)

    def closed(_: str) -> str:
        raise EOFError

    said = Said()
    code = await script.run(url_of(database), "development", [IDLE], apply=True, say=said, ask=closed)
    assert code == 1
    assert await rows(database) == before


async def test_apply_deletes_only_the_named_account_and_its_rows(database: Database) -> None:
    ids = await people(database)

    code, said = await delete(database, "  " + IDLE.upper(), apply=True)

    assert code == 0, said.text
    async with database.sessions() as session:
        assert set((await session.scalars(select(User.email))).all()) == {ADMIN, KEPT, GONE}
        for column in (UserSession.user_id, Notification.user_id):
            assert set((await session.scalars(select(column))).all()) == {ids[ADMIN], ids[KEPT], ids[GONE]}
        assert set((await session.scalars(select(LoginAttempt.email))).all()) == {ADMIN, KEPT, GONE}
        entry = (await session.scalars(select(AuditLog))).one()
        assert entry.action == "user_deleted_by_script" and entry.subject_id == str(ids[IDLE])
        assert IDLE not in f"{entry.subject_label}{entry.details}"


async def test_project_work_blocks_apply_without_the_extra_flag(database: Database) -> None:
    ids = await people(database)
    await work(database, ids)
    before = await rows(database)

    code, said = await delete(database, GONE, apply=True)

    assert code == 2 and said.asked == 0
    assert "--include-project-work" in said.text
    assert await rows(database) == before


async def test_project_work_is_removed_without_breaking_the_checklist(database: Database) -> None:
    ids = await people(database)
    steps = await work(database, ids)

    code, said = await delete(database, GONE, apply=True, include_project_work=True)

    assert code == 0, said.text
    async with database.sessions() as session:
        found = {s.title: s for s in (await session.scalars(select(ChecklistStep))).all()}
        # completed by the deleted engineer: reopened
        assert (found["mine"].state, found["mine"].done, found["mine"].completed_by) == ("pending", False, None)
        # completed by the other, but its only evidence was the deleted engineer's: reopened too
        assert (found["shared"].state, found["shared"].completed_by) == ("pending", None)
        assert (found["theirs"].state, found["theirs"].completed_by) == ("complete", ids[KEPT])
        assert (found["skipped"].state, found["skipped"].skipped_by, found["skipped"].skip_reason) == (
            "pending",
            None,
            None,
        )
        # an added step nobody else touched is gone; one with the other's evidence stays as an ordinary step
        assert "added" not in found and found["added_used"].added_by is None
        assert sorted(s.position for s in found.values()) == [1, 2, 3, 4, 5]
        evidence = (await session.scalars(select(ChecklistEvidence))).all()
        assert {(e.step_id, e.uploaded_by) for e in evidence} == {
            (steps["theirs"], ids[KEPT]),
            (steps["added_used"], ids[KEPT]),
        }
        assert await session.scalar(select(func.count()).select_from(StoredFile)) == 2
        assert (await session.scalars(select(ChecklistComment.author_id))).all() == [ids[KEPT]]
        # the engineer who stays keeps view-only access: the handover is still a handover
        assignment = (await session.scalars(select(ProjectAssignment))).one()
        assert (assignment.engineer_id, assignment.handed_over_to) == (ids[KEPT], ids[ADMIN])


@pytest.mark.parametrize(
    ("emails", "message"),
    [
        ((ADMIN,), "An Admin is never deleted"),
        ((IDLE, ADMIN), "An Admin is never deleted"),
        ((IDLE, "nobody@test.com"), "No account has this email"),
        ((), "Name each account with --email"),
    ],
)
async def test_refused_accounts(database: Database, emails: tuple[str, ...], message: str) -> None:
    await people(database)
    before = await rows(database)

    code, said = await delete(database, *emails, apply=True)

    assert code == 2 and said.asked == 0 and message in said.text
    assert await rows(database) == before


async def test_refused_when_no_active_admin_would_be_left(database: Database) -> None:
    await people(database, admin_active=False)
    before = await rows(database)

    code, said = await delete(database, IDLE, apply=True)

    assert code == 2 and "no active Admin" in said.text
    assert await rows(database) == before


@pytest.mark.parametrize(
    ("url", "environment"),
    [
        ("postgresql+asyncpg://u:p@db.example.invalid:5432/projectone", "development"),
        ("postgresql+asyncpg://u:p@localhost:5432/projectone", "production"),
    ],
)
async def test_refused_away_from_the_local_development_database(url: str, environment: str) -> None:
    said = Said()
    code = await script.run(url, environment, [IDLE], apply=True, say=said, ask=said.ask)
    assert code == 2 and said.asked == 0 and said.text.startswith("Refused.")


async def test_a_failure_rolls_everything_back(database: Database, monkeypatch: pytest.MonkeyPatch) -> None:
    ids = await people(database)
    await work(database, ids)
    before = await rows(database)

    async def fail(*_: object) -> None:
        raise RuntimeError("invented failure")

    monkeypatch.setattr(script, "write_audit", fail)  # the very last thing the script does
    with pytest.raises(RuntimeError):
        await delete(database, GONE, apply=True, include_project_work=True)
    assert await rows(database) == before


async def test_admin_work_blocks_apply(database: Database) -> None:
    ids = await people(database)
    await work(database, ids)
    async with database.sessions() as session, session.begin():
        await session.execute(
            text("UPDATE project_assignments SET assigned_by = :gone WHERE engineer_id = :kept"),
            {"gone": ids[GONE], "kept": ids[KEPT]},
        )
    before = await rows(database)

    code, said = await delete(database, GONE, apply=True, include_project_work=True)

    assert code == 2 and "Admin work" in said.text
    assert await rows(database) == before


async def test_the_script_knows_every_foreign_key_to_users(database: Database) -> None:
    async with database.sessions() as session:
        found = await session.execute(
            text(
                "SELECT c.conrelid::regclass::text, a.attname FROM pg_constraint c "
                "JOIN pg_attribute a ON a.attrelid = c.conrelid AND a.attnum = ANY (c.conkey) "
                "WHERE c.contype = 'f' AND c.confrelid = 'users'::regclass"
            )
        )
        assert {(table, column) for table, column in found.all()} == set(script.USER_REFERENCES)


@pytest.mark.parametrize(("environment", "engineers"), [("development", DEV_ENGINEER_COUNT), ("production", 10)])
async def test_the_seed_script_makes_two_engineers_in_development_only(
    database: Database, monkeypatch: pytest.MonkeyPatch, environment: str, engineers: int
) -> None:
    seed = load("seed_accounts")
    monkeypatch.setattr(seed, "get_settings", lambda: type("S", (), {"is_development": environment == "development"})())
    monkeypatch.setenv("ADMIN_EMAIL", ADMIN)
    monkeypatch.setenv("ADMIN_PASSWORD", "an invented admin pass")
    monkeypatch.setenv("DEFAULT_ENGINEER_PASSWORD", "an invented starter")
    monkeypatch.delenv("ENGINEER_EMAIL_DOMAIN", raising=False)
    async with database.sessions() as session, session.begin():
        await seed_roles(session)

    made = await seed.seed(url_of(database))

    assert [s.email for s in made if s.role == "engineer"] == [
        f"engineer{n:02d}@test.com" for n in range(1, engineers + 1)
    ]

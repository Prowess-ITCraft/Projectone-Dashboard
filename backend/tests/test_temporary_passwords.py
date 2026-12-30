"""Temporary passwords: random, shown once, valid for 48 hours and changed at the first sign-in."""

import asyncio
import re
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
from sqlalchemy import func, select, text, update
from sqlalchemy.ext.asyncio import create_async_engine

from app.config import Settings
from app.db import Database
from app.domain.password_rules import password_problem
from app.models import AuditLog, User, UserSession
from app.services.auth import generate_password
from tests.conftest import BACKEND, Clients, migrate, scratch_database
from tests.test_accounts_and_access import PASSWORD, login, make_user, signed_in

OWN = "Tall-ladder-42"


async def add(admin: httpx.AsyncClient, email: str = "new@test.com") -> dict[str, Any]:
    response = await admin.post("/users", json={"full_name": "  New   Person ", "email": email})
    assert response.status_code == 201, response.text
    assert response.headers["cache-control"] == "no-store"
    body: dict[str, Any] = response.json()
    return body


async def change(client: httpx.AsyncClient, current: str, new: str) -> httpx.Response:
    return await client.post("/auth/change-password", json={"current_password": current, "new_password": new})


async def expire(database: Database, email: str) -> None:
    async with database.sessions() as session, session.begin():
        past = datetime.now(UTC) - timedelta(seconds=1)
        await session.execute(update(User).where(User.email == email).values(temporary_password_expires_at=past))


def test_generated_passwords_differ_meet_the_rules_and_have_no_look_alikes() -> None:
    made = {generate_password() for _ in range(200)}
    assert len(made) == 200
    for password in made:
        assert password_problem(password) is None
        assert re.fullmatch(r"(?:[a-zA-Z2-9]{4}-){3}[a-zA-Z2-9]{4}", password)
        assert not set(password) & set("0O1lI")


async def test_a_new_engineer_gets_their_own_password_once_and_chooses_another(
    make_client: Clients, database: Database
) -> None:
    await make_user(database, "admin@test.com", "admin")
    admin = await signed_in(make_client, "admin@test.com")
    body = await add(admin, "New@Test.com")
    user, password = body["user"], body["temporary_password"]
    assert (user["full_name"], user["email"], user["must_change_password"]) == ("New Person", "new@test.com", True)
    left = datetime.fromisoformat(user["temporary_password_expires_at"]) - datetime.now(UTC)
    assert timedelta(hours=47, minutes=59) < left <= timedelta(hours=48)
    assert (await admin.post("/users", json={"full_name": "Again", "email": "new@test.com"})).status_code == 409
    assert (await add(admin, "second@test.com"))["temporary_password"] != password

    # it is in no later answer, not in the audit log, and the database has only a hash
    assert password not in (await admin.get("/users")).text
    assert (await admin.get(f"/users/{user['id']}/login-details")).status_code == 404
    async with database.sessions() as session:
        stored = (await session.execute(select(User).where(User.email == "new@test.com"))).scalar_one()
        assert stored.password_hash and password not in stored.password_hash
        logged = (await session.execute(text("SELECT string_agg(a::text, ' ') FROM audit_log a"))).scalar_one()
        assert password not in logged

    engineer = await signed_in(make_client, "new@test.com", password)
    for path in ("/my/projects", "/assignments", "/notifications"):
        assert (await engineer.get(path)).json()["code"] == "password_change_required", path
    assert (await change(engineer, password, password)).json()["code"] == "weak_password"
    done = await change(engineer, password, OWN)
    assert done.json()["must_change_password"] is False
    assert (await engineer.get("/my/projects")).status_code == 200
    listed = {u["email"]: u for u in (await admin.get("/users")).json()}
    assert listed["new@test.com"]["temporary_password_expires_at"] is None
    assert (await login(make_client(), "new@test.com", password)).status_code == 401


async def test_a_reset_ends_the_sessions_and_the_old_password(make_client: Clients, database: Database) -> None:
    await make_user(database, "admin@test.com", "admin")
    engineer_id = await make_user(database, "eng@test.com")
    admin = await signed_in(make_client, "admin@test.com")
    engineer = await signed_in(make_client, "eng@test.com")
    reset = await admin.post(f"/users/{engineer_id}/reset-password")
    assert reset.headers["cache-control"] == "no-store"
    first = reset.json()["temporary_password"]
    assert (await engineer.get("/me")).status_code == 401
    assert (await login(make_client(), "eng@test.com", PASSWORD)).status_code == 401
    # a second reset replaces the first
    second = (await admin.post(f"/users/{engineer_id}/reset-password")).json()["temporary_password"]
    assert first != second
    assert (await login(make_client(), "eng@test.com", first)).status_code == 401
    assert (await login(make_client(), "eng@test.com", second)).json()["must_change_password"] is True


async def test_an_expired_password_opens_nothing_and_only_its_holder_is_told(
    make_client: Clients, database: Database
) -> None:
    await make_user(database, "admin@test.com", "admin")
    admin = await signed_in(make_client, "admin@test.com")
    body = await add(admin)
    password = body["temporary_password"]
    early = await signed_in(make_client, "new@test.com", password)
    await expire(database, "new@test.com")

    # signed in before it expired, but too late to choose a password with it
    late = await change(early, password, OWN)
    assert (late.status_code, late.json()["code"]) == (400, "temporary_password_expired")

    client = make_client()
    refused = await login(client, "new@test.com", password)
    assert (refused.status_code, refused.json()["code"]) == (401, "temporary_password_expired")
    assert "set-cookie" not in refused.headers
    guess = await login(client, "new@test.com", "Wrong-guess-77")
    assert guess.json()["code"] == "invalid_credentials"
    # a deactivated account keeps the usual answer
    await admin.post(f"/users/{body['user']['id']}/deactivate")
    assert (await login(client, "new@test.com", password)).json()["code"] == "invalid_credentials"
    await admin.post(f"/users/{body['user']['id']}/activate")

    again = (await admin.post(f"/users/{body['user']['id']}/reset-password")).json()["temporary_password"]
    assert (await login(client, "new@test.com", again)).status_code == 200


async def test_no_session_of_the_old_password_survives_a_reset_at_the_same_moment(
    make_client: Clients, database: Database
) -> None:
    await make_user(database, "admin@test.com", "admin")
    engineer_id = await make_user(database, "eng@test.com")
    admin = await signed_in(make_client, "admin@test.com")
    for _ in range(4):
        password = (await admin.post(f"/users/{engineer_id}/reset-password")).json()["temporary_password"]
        await asyncio.gather(
            admin.post(f"/users/{engineer_id}/reset-password"),
            *(login(make_client(), "eng@test.com", password) for _ in range(4)),
        )
        async with database.sessions() as session:
            left = select(func.count()).select_from(UserSession).where(UserSession.user_id == engineer_id)
            assert (await session.execute(left)).scalar_one() == 0


async def test_only_an_admin_can_reset_a_password(make_client: Clients, database: Database) -> None:
    other = await make_user(database, "other@test.com")
    await make_user(database, "eng@test.com")
    engineer = await signed_in(make_client, "eng@test.com")
    assert (await engineer.post(f"/users/{other}/reset-password")).status_code == 403
    assert (await login(make_client(), "other@test.com", PASSWORD)).status_code == 200
    async with database.sessions() as session:
        resets = select(func.count()).select_from(AuditLog).where(AuditLog.action == "password_reset")
        assert (await session.execute(resets)).scalar_one() == 0


def test_the_api_and_the_production_setup_no_longer_know_a_shared_password() -> None:
    assert "default_engineer_password" not in Settings.model_fields
    for name in ("docker-compose.prod.yml", ".env.prod.example"):
        assert "DEFAULT_ENGINEER_PASSWORD" not in (BACKEND.parent / name).read_text(encoding="utf-8"), name


async def test_migration_0015_stops_the_shared_password_and_gives_other_pending_ones_48_hours(admin_url: str) -> None:
    accounts = {  # email: (hash, must change, holds the shared default)
        "shared@test.com": ("h", True, True),
        "pending@test.com": ("h", True, False),
        "own@test.com": ("h", False, False),
        "dev@test.com": (None, False, False),
    }
    async with scratch_database(admin_url, None) as url:
        await migrate(url, "0014")
        engine = create_async_engine(url)
        async with engine.begin() as conn:
            for email, (hashed, must, shared) in accounts.items():
                user_id = uuid.uuid4()
                await conn.execute(
                    text(
                        "INSERT INTO users (id, full_name, email, password_hash, role, must_change_password, "
                        "password_is_default) VALUES (:id, 'A', :email, :hash, 'engineer', :must, :shared)"
                    ),
                    {"id": user_id, "email": email, "hash": hashed, "must": must, "shared": shared},
                )
                await conn.execute(
                    text("INSERT INTO sessions (id, user_id, last_seen_at, expires_at) VALUES (:s, :u, now(), now())"),
                    {"s": email, "u": user_id},
                )
        await migrate(url, "0015")
        async with engine.connect() as conn:
            hours = "extract(epoch FROM temporary_password_expires_at - now()) / 3600"
            rows = await conn.execute(text(f"SELECT email, {hours}, must_change_password FROM users"))  # noqa: S608
            found = {email: (left, must) for email, left, must in rows}
            sessions = set((await conn.execute(text("SELECT id FROM sessions"))).scalars())
        assert found["shared@test.com"][0] <= 0 and found["shared@test.com"][1]
        assert 47.9 < found["pending@test.com"][0] <= 48
        assert found["own@test.com"] == (None, False) and found["dev@test.com"] == (None, False)
        assert sessions == set(accounts) - {"shared@test.com"}
        await engine.dispose()
        await migrate(url, "0014", down=True)
        await migrate(url)

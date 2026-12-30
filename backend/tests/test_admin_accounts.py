"""Admin accounts: made and reset only by the command on the server, and never without one who can sign in."""

import asyncio
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from sqlalchemy import select, update

from app.db import Database
from app.errors import AppError
from app.models import AuditLog, User
from tests.conftest import Clients
from tests.test_accounts_and_access import PASSWORD, login, make_user, signed_in
from tests.test_delete_engineers_script import load

script = load("admin_account")
OWN = "Tall-ladder-42"


async def command(database: Database, *argv: str) -> list[str]:
    url = database.engine.url.render_as_string(hide_password=False)
    lines: list[str] = await script.run(url, script.arguments(argv))
    return lines


def password_in(lines: list[str]) -> str:
    return next(line for line in lines if line.startswith("Temporary password: ")).split(": ")[1]


async def test_the_command_creates_an_admin_who_must_choose_a_password(
    make_client: Clients, database: Database
) -> None:
    lines = await command(database, "create", "--email", "Boss@Test.com", "--name", " Head  Admin ")
    assert "no other Admin can sign in" in lines[-1]
    password = password_in(lines)
    client = await signed_in(make_client, "boss@test.com", password)
    me = (await client.get("/me")).json()
    assert (me["full_name"], me["role"], me["must_change_password"]) == ("Head Admin", "admin", True)
    assert (await client.get("/users")).status_code == 403
    changed = await client.post("/auth/change-password", json={"current_password": password, "new_password": OWN})
    assert changed.status_code == 200
    assert (await client.get("/users")).status_code == 200
    # a second one gets no warning, now that the first can sign in
    assert "Warning" not in " ".join(
        await command(database, "create", "--email", "two@test.com", "--name", "Second Person")
    )
    async with database.sessions() as session:
        rows = (await session.execute(select(AuditLog).where(AuditLog.action == "admin_created"))).scalars().all()
    assert [r.reason for r in rows] == ["Command on the server"] * 2
    assert all(password not in str((r.after, r.details, r.reason)) for r in rows)


async def test_the_command_resets_an_admin_and_ends_their_sessions(make_client: Clients, database: Database) -> None:
    await make_user(database, "boss@test.com", "admin")
    client = await signed_in(make_client, "boss@test.com")
    password = password_in(await command(database, "reset", "--email", "BOSS@test.com"))
    assert (await client.get("/me")).status_code == 401
    assert (await login(make_client(), "boss@test.com", PASSWORD)).status_code == 401
    assert (await login(make_client(), "boss@test.com", password)).json()["must_change_password"] is True


async def test_the_command_refuses_what_it_cannot_do_and_changes_nothing(
    make_client: Clients, database: Database
) -> None:
    await make_user(database, "eng@test.com")
    await make_user(database, "gone@test.com", "admin", active=False)
    for argv, code in (
        (("create", "--email", "eng@test.com", "--name", "Some One"), "email_taken"),
        (("create", "--email", "not-an-email", "--name", "Some One"), "invalid_email"),
        (("create", "--email", "new@test.com", "--name", "  "), "invalid_name"),
        (("reset", "--email", "eng@test.com"), "not_found"),
        (("reset", "--email", "gone@test.com"), "account_deactivated"),
    ):
        with pytest.raises(AppError) as refused:
            await command(database, *argv)
        assert refused.value.code == code
    assert (await login(make_client(), "eng@test.com", PASSWORD)).status_code == 200


async def test_the_users_page_cannot_reset_or_create_an_admin(make_client: Clients, database: Database) -> None:
    await make_user(database, "admin@test.com", "admin")
    other = await make_user(database, "other@test.com", "admin")
    admin = await signed_in(make_client, "admin@test.com")
    refused = await admin.post(f"/users/{other}/reset-password")
    assert (refused.status_code, refused.json()["code"]) == (409, "admin_reset_on_server")
    assert (await login(make_client(), "other@test.com", PASSWORD)).status_code == 200
    made = await admin.post("/users", json={"full_name": "New Person", "email": "new@test.com", "role": "admin"})
    assert made.json()["user"]["role"] == "engineer"


async def test_an_admin_can_be_deactivated_while_another_can_sign_in(make_client: Clients, database: Database) -> None:
    own = await make_user(database, "admin@test.com", "admin")
    other = await make_user(database, "other@test.com", "admin")
    admin = await signed_in(make_client, "admin@test.com")
    assert (await admin.post(f"/users/{own}/deactivate")).json()["code"] == "cannot_deactivate_self"
    assert (await admin.post(f"/users/{other}/deactivate")).json()["is_active"] is False


@pytest.mark.parametrize("other", ["temporary password", "deactivated", "no password"])
async def test_the_last_admin_who_can_sign_in_stays_whatever_other_admins_exist(
    make_client: Clients, database: Database, other: str
) -> None:
    last = await make_user(database, "last@test.com", "admin")
    unusable = await make_user(database, "other@test.com", "admin")
    states: dict[str, dict[str, Any]] = {
        "temporary password": {"temporary_password_expires_at": datetime.now(UTC) + timedelta(hours=40)},
        "deactivated": {"is_active": False},
        "no password": {"password_hash": None},
    }
    async with database.sessions() as session, session.begin():
        await session.execute(update(User).where(User.id == unusable).values(**states[other]))
        session.add(User(full_name="Asha", email="asha@dev.local", role="admin"))
    # the development header acts as an Admin who has no password of their own
    asha = make_client(**{"X-Dev-User": "asha"})
    refused = await asha.post(f"/users/{last}/deactivate")
    assert (refused.status_code, refused.json()["code"]) == (409, "last_admin")
    assert (await login(make_client(), "last@test.com", PASSWORD)).status_code == 200


async def test_two_admins_deactivating_each_other_at_once_leave_one(make_client: Clients, database: Database) -> None:
    ids: list[uuid.UUID] = [await make_user(database, f"boss{n}@test.com", "admin") for n in range(2)]
    first, second = [await signed_in(make_client, f"boss{n}@test.com") for n in range(2)]
    for _ in range(5):
        answers = await asyncio.gather(
            first.post(f"/users/{ids[1]}/deactivate"), second.post(f"/users/{ids[0]}/deactivate")
        )
        assert sorted(r.status_code for r in answers)[0] == 200
        assert sorted(r.status_code for r in answers)[1] in (401, 403, 409)
        async with database.sessions() as session, session.begin():
            active = (await session.execute(select(User.id).where(User.is_active.is_(True)))).scalars().all()
            assert len(active) == 1
            await session.execute(update(User).values(is_active=True))
        first, second = [await signed_in(make_client, f"boss{n}@test.com") for n in range(2)]


async def test_a_deactivation_waits_for_another_one_and_then_sees_its_result(
    make_client: Clients, database: Database
) -> None:
    """The same meeting of two requests, with the order forced: the second one starts while the first is unfinished."""
    from app.services import users

    ids = [await make_user(database, f"boss{n}@test.com", "admin") for n in range(2)]
    second = await signed_in(make_client, "boss1@test.com")
    async with database.sessions() as session, session.begin():
        actor = await session.get_one(User, ids[0])
        await users.set_active(session, actor, ids[1], False)
        waiting = asyncio.create_task(second.post(f"/users/{ids[0]}/deactivate"))
        await asyncio.sleep(0.5)
        assert not waiting.done()
    answer = await waiting
    assert (answer.status_code, answer.json()["code"]) == (409, "last_admin")

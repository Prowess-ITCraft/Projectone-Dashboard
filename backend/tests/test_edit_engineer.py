"""Editing an engineer's name and email, by an Admin only."""

import uuid

import httpx
from sqlalchemy import select

from app.db import Database
from app.models import AuditLog, User
from tests.conftest import Clients
from tests.test_accounts_and_access import PASSWORD, login, make_user, signed_in


async def edit(client: httpx.AsyncClient, user_id: uuid.UUID, name: str, email: str, **more: str) -> httpx.Response:
    return await client.patch(f"/users/{user_id}", json={"full_name": name, "email": email, **more})


async def changes(database: Database) -> list[tuple[str, object, object]]:
    async with database.sessions() as session:
        query = select(AuditLog).where(AuditLog.action.in_(("user_renamed", "user_email_changed", "password_reset")))
        rows = (await session.execute(query.order_by(AuditLog.at))).scalars()
        return [(r.action, r.before, r.after) for r in rows]


async def test_a_new_name_keeps_the_session_and_the_password(make_client: Clients, database: Database) -> None:
    await make_user(database, "admin@test.com", "admin")
    engineer_id = await make_user(database, "eng@test.com", name="Old Name")
    admin, engineer = await signed_in(make_client, "admin@test.com"), await signed_in(make_client, "eng@test.com")
    answer = await edit(admin, engineer_id, "  Priya   Shah ", "ENG@test.com")
    assert answer.status_code == 200, answer.text
    assert (answer.json()["user"]["full_name"], answer.json()["temporary_password"]) == ("Priya Shah", None)
    assert (await engineer.get("/me")).json()["full_name"] == "Priya Shah"
    assert await changes(database) == [("user_renamed", {"full_name": "Old Name"}, {"full_name": "Priya Shah"})]
    # saving again without a change records nothing
    await edit(admin, engineer_id, "Priya Shah", "eng@test.com")
    assert len(await changes(database)) == 1


async def test_a_new_email_signs_the_engineer_out_and_gives_a_temporary_password(
    make_client: Clients, database: Database
) -> None:
    await make_user(database, "admin@test.com", "admin")
    engineer_id = await make_user(database, "eng@test.com", name="Priya Shah")
    admin, engineer = await signed_in(make_client, "admin@test.com"), await signed_in(make_client, "eng@test.com")
    answer = await edit(admin, engineer_id, "Priya Shah", "Priya@Test.com")
    assert answer.headers["cache-control"] == "no-store"
    body = answer.json()
    assert (body["user"]["email"], body["user"]["must_change_password"]) == ("priya@test.com", True)
    assert body["user"]["temporary_password_expires_at"]
    assert (await engineer.get("/me")).status_code == 401
    assert (await login(make_client(), "eng@test.com", PASSWORD)).status_code == 401
    assert (await login(make_client(), "priya@test.com", PASSWORD)).status_code == 401
    assert (await login(make_client(), "priya@test.com", body["temporary_password"])).status_code == 200
    assert await changes(database) == [("user_email_changed", {"email": "eng@test.com"}, {"email": "priya@test.com"})]


async def test_what_cannot_be_edited_is_refused_and_changes_nothing(make_client: Clients, database: Database) -> None:
    await make_user(database, "admin@test.com", "admin")
    other_admin = await make_user(database, "other@test.com", "admin")
    engineer_id = await make_user(database, "eng@test.com", name="Priya Shah")
    await make_user(database, "taken@test.com")
    admin, engineer = await signed_in(make_client, "admin@test.com"), await signed_in(make_client, "eng@test.com")
    refusals = [
        (await edit(admin, engineer_id, "Someone", "eng@test.com", role="admin"), 422, "invalid_request"),
        (await edit(admin, engineer_id, "Someone", "TAKEN@test.com"), 409, "email_taken"),
        (await edit(admin, engineer_id, "Someone", "not an email"), 400, "invalid_email"),
        (await edit(admin, engineer_id, "   ", "new@test.com"), 400, "invalid_name"),
        (await edit(admin, other_admin, "Someone", "new@test.com"), 409, "not_an_engineer"),
        (await edit(admin, uuid.uuid4(), "Someone", "new@test.com"), 404, "not_found"),
        (await edit(engineer, engineer_id, "Someone", "eng@test.com"), 403, "forbidden"),
    ]
    assert [(r.status_code, r.json()["code"]) for r, _, _ in refusals] == [
        (status, code) for _, status, code in refusals
    ]
    assert await changes(database) == []
    async with database.sessions() as session:
        user = await session.get_one(User, engineer_id)
        assert (user.full_name, user.email, user.role) == ("Priya Shah", "eng@test.com", "engineer")
    assert (await engineer.get("/me")).status_code == 200

"""A browser that has signed in before is not kept out by other people's wrong passwords, and has its own limit."""

import asyncio
from collections import Counter
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from sqlalchemy import func, select, text, update

from app.db import Database
from app.models import RememberedBrowser
from app.services.auth import BROWSER_COOKIE, token_key
from tests.conftest import Clients
from tests.test_accounts_and_access import PASSWORD, login, make_user, signed_in

ENG, OTHER = "eng@test.com", "other@test.com"
WRONG = "Wrong-guess-77"


async def attack(make_client: Clients, email: str = ENG) -> None:
    """Someone else, in a browser of their own, uses up the limit for this email."""
    stranger = make_client()
    for _ in range(5):
        assert (await login(stranger, email, WRONG)).status_code == 401
    assert (await login(stranger, email, PASSWORD)).status_code == 429


async def remembered(database: Database) -> int:
    async with database.sessions() as session:
        return (await session.execute(select(func.count()).select_from(RememberedBrowser))).scalar_one()


def with_cookie(make_client: Clients, value: str) -> httpx.AsyncClient:
    client = make_client()
    client.cookies.set(BROWSER_COOKIE, value)
    return client


async def test_a_remembered_browser_signs_in_while_the_email_is_locked(
    make_client: Clients, database: Database
) -> None:
    await make_user(database, ENG)
    mine = await signed_in(make_client, ENG)
    assert (await mine.post("/auth/logout")).status_code == 204  # signing out does not forget the browser
    await attack(make_client)
    assert (await login(mine, ENG, PASSWORD)).status_code == 200
    # a browser that has never signed in is still kept out
    assert (await login(make_client(), ENG, PASSWORD)).status_code == 429


async def test_a_remembered_browser_has_its_own_limit_also_for_attempts_sent_together(
    make_client: Clients, database: Database
) -> None:
    await make_user(database, ENG)
    mine = await signed_in(make_client, ENG)
    answers = await asyncio.gather(*(login(mine, ENG, WRONG) for _ in range(12)))
    assert Counter(r.status_code for r in answers) == {401: 5, 429: 7}
    assert (await login(mine, ENG, PASSWORD)).status_code == 429


async def test_the_limit_of_the_address_holds_for_a_remembered_browser_too(
    make_client: Clients, database: Database
) -> None:
    await make_user(database, ENG)
    mine = await signed_in(make_client, ENG)
    stranger = make_client()
    for n in range(20):
        assert (await login(stranger, f"nobody{n}@test.com", WRONG)).status_code == 401
    assert (await login(mine, ENG, PASSWORD)).status_code == 429


async def test_being_remembered_for_one_person_helps_with_no_other(make_client: Clients, database: Database) -> None:
    await make_user(database, ENG)
    await make_user(database, OTHER)
    mine = await signed_in(make_client, ENG)
    await attack(make_client, OTHER)
    assert (await login(mine, OTHER, PASSWORD)).status_code == 429


async def test_people_sharing_a_browser_are_each_remembered_and_cannot_clear_each_others_failures(
    make_client: Clients, database: Database
) -> None:
    await make_user(database, ENG)
    await make_user(database, OTHER)
    shared = await signed_in(make_client, ENG)
    assert (await login(shared, OTHER, PASSWORD)).status_code == 200
    await attack(make_client)
    assert (await login(shared, ENG, PASSWORD)).status_code == 200
    assert await remembered(database) == 2
    for _ in range(5):
        assert (await login(shared, ENG, WRONG)).status_code == 401
    assert (await login(shared, OTHER, PASSWORD)).status_code == 200  # changes the cookie, not the count
    assert (await login(shared, ENG, WRONG)).status_code == 429


async def test_the_cookie_is_private_changes_at_every_sign_in_and_only_its_hash_is_stored(
    make_client: Clients, database: Database
) -> None:
    await make_user(database, ENG)
    mine = make_client("production")
    answer = await login(mine, ENG, PASSWORD)
    header = next(h for h in answer.headers.get_list("set-cookie") if h.startswith(BROWSER_COOKIE))
    for part in ("HttpOnly", "Secure", "SameSite=strict", f"Max-Age={90 * 24 * 3600}"):
        assert part in header
    old = header.split("=", 1)[1].split(";")[0]
    assert old not in answer.text
    async with database.sessions() as session:
        stored = (
            await session.execute(text("SELECT string_agg(b::text, ' ') FROM remembered_browsers b"))
        ).scalar_one()
    assert token_key(old) in stored and old not in stored

    again = with_cookie(make_client, old)
    assert (await login(again, ENG, PASSWORD)).status_code == 200
    assert await remembered(database) == 1  # the same browser, not a second one
    await attack(make_client)
    assert (await login(with_cookie(make_client, old), ENG, PASSWORD)).status_code == 429
    assert (await login(again, ENG, PASSWORD)).status_code == 200


async def test_a_failed_sign_in_and_a_made_up_cookie_are_never_remembered(
    make_client: Clients, database: Database
) -> None:
    await make_user(database, ENG)
    made_up = with_cookie(make_client, "invented")
    refused = await login(made_up, ENG, WRONG)
    assert "set-cookie" not in refused.headers
    assert await remembered(database) == 0
    for _ in range(4):
        await login(made_up, ENG, WRONG)
    assert (await login(made_up, ENG, PASSWORD)).status_code == 429


async def test_the_cookie_alone_signs_nobody_in(make_client: Clients, database: Database) -> None:
    await make_user(database, ENG)
    mine = await signed_in(make_client, ENG)
    assert (await with_cookie(make_client, mine.cookies[BROWSER_COOKIE]).get("/me")).status_code == 401


async def test_a_browser_is_forgotten_after_its_time(make_client: Clients, database: Database) -> None:
    await make_user(database, ENG)
    mine = await signed_in(make_client, ENG)
    async with database.sessions() as session, session.begin():
        await session.execute(update(RememberedBrowser).values(expires_at=datetime.now(UTC) - timedelta(seconds=1)))
    await attack(make_client)
    assert (await login(mine, ENG, PASSWORD)).status_code == 429


@pytest.mark.parametrize("event", ["reset", "email", "change", "deactivate"])
async def test_a_reset_a_change_and_a_deactivation_forget_every_browser_of_that_person_only(
    make_client: Clients, database: Database, event: str
) -> None:
    await make_user(database, "admin@test.com", "admin")
    engineer_id = await make_user(database, ENG)
    admin = await signed_in(make_client, "admin@test.com")
    mine = await signed_in(make_client, ENG)
    await signed_in(make_client, ENG)
    assert await remembered(database) == 3
    email, password = ENG, PASSWORD
    if event == "reset":
        password = (await admin.post(f"/users/{engineer_id}/reset-password")).json()["temporary_password"]
    elif event == "email":
        email = "moved@test.com"
        answer = await admin.patch(f"/users/{engineer_id}", json={"full_name": "Eng", "email": email})
        password = answer.json()["temporary_password"]
    elif event == "change":
        password = "Tall-ladder-42"
        body = {"current_password": PASSWORD, "new_password": password}
        assert (await mine.post("/auth/change-password", json=body)).status_code == 200
    else:
        await admin.post(f"/users/{engineer_id}/deactivate")
        await admin.post(f"/users/{engineer_id}/activate")
    assert await remembered(database) == 1  # the Admin's own
    stranger = make_client()
    for _ in range(5):
        assert (await login(stranger, email, WRONG)).status_code == 401
    assert (await login(mine, email, password)).status_code == 429

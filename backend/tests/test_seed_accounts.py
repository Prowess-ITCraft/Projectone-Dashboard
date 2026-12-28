"""The first accounts: an Admin everywhere, and two engineers in development only."""

import pytest
from sqlalchemy import select

from app.db import Database
from app.errors import AppError
from app.models import User
from app.services.accounts import Seeded, seed_accounts
from app.services.auth import hash_password, verify_password
from tests.conftest import DEFAULT_PASSWORD, Clients
from tests.test_accounts_and_access import login

ADMIN_PASSWORD = "Head-office-pass-1"


async def seed(database: Database, *, development: bool, default_password: str = DEFAULT_PASSWORD) -> list[Seeded]:
    async with database.sessions() as session, session.begin():
        return await seed_accounts(
            session,
            admin_email="Boss@Example.com",
            admin_password=ADMIN_PASSWORD,
            default_password=default_password,
            development=development,
        )


async def accounts(database: Database) -> dict[str, User]:
    async with database.sessions() as session:
        return {u.email: u for u in (await session.execute(select(User))).scalars()}


async def test_production_gets_an_admin_and_no_engineer_even_with_a_shared_password_set(database: Database) -> None:
    assert [(s.email, s.role) for s in await seed(database, development=False)] == [("boss@example.com", "admin")]
    assert [u.role for u in (await accounts(database)).values()] == ["admin"]


async def test_production_needs_no_shared_password(database: Database) -> None:
    assert len(await seed(database, development=False, default_password="")) == 1


async def test_development_gets_two_engineers_who_can_sign_in(make_client: Clients, database: Database) -> None:
    made = await seed(database, development=True)
    assert [s.email for s in made] == ["boss@example.com", "engineer01@example.com", "engineer02@example.com"]
    found = await accounts(database)
    assert set(found) == {s.email for s in made}
    for email in ("engineer01@example.com", "engineer02@example.com"):
        assert DEFAULT_PASSWORD not in (found[email].password_hash or "")
        # no expiry: a development database is often used days after it was seeded
        assert found[email].temporary_password_expires_at is None
        answer = await login(make_client(), email, DEFAULT_PASSWORD)
        assert answer.json()["must_change_password"] is True


async def test_development_refuses_a_shared_password_that_breaks_the_rules(database: Database) -> None:
    with pytest.raises(AppError, match="DEFAULT_ENGINEER_PASSWORD: Add an uppercase letter"):
        await seed(database, development=True, default_password="starter-pass-1")
    assert not await accounts(database)


async def test_seeding_again_creates_nothing_and_keeps_a_chosen_password(database: Database) -> None:
    await seed(database, development=True)
    async with database.sessions() as session, session.begin():
        chosen = (await session.execute(select(User).where(User.email == "engineer01@example.com"))).scalar_one()
        chosen.password_hash = await hash_password("Tall-ladder-42")
        chosen.must_change_password = False
    again = await seed(database, development=True, default_password="Different-start-1")
    assert not any(s.created for s in again)
    found = await accounts(database)
    assert len(found) == 3
    assert await verify_password(found["engineer01@example.com"].password_hash, "Tall-ladder-42")
    assert not found["engineer01@example.com"].must_change_password
    assert await verify_password(found["engineer02@example.com"].password_hash, DEFAULT_PASSWORD)

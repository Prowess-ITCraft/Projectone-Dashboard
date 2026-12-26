import httpx
import pytest
from sqlalchemy import func, select

from app.db import Database
from app.main import create_app
from app.models import AuditLog, Counter, User
from app.services.counters import next_customer_number
from tests.conftest import Clients, as_user, settings_for
from tests.test_accounts_and_access import PASSWORD, create_project, login, make_user, signed_in


async def test_seed_creates_an_admin_and_an_engineer_and_can_run_twice(
    make_client: Clients, database: Database
) -> None:
    client = make_client()
    first = await client.post("/dev/seed")
    second = await client.post("/dev/seed")
    assert first.json() == second.json() == {"users": ["asha@dev.local", "ravi@dev.local"]}
    async with database.sessions() as session:
        users = (await session.execute(select(User).order_by(User.email))).scalars().all()
    assert [(u.email, u.role) for u in users] == [("asha@dev.local", "admin"), ("ravi@dev.local", "engineer")]


async def test_reset_is_for_an_admin_only(seeded: httpx.AsyncClient, make_client: Clients) -> None:
    anonymous = await make_client().post("/dev/reset")
    engineer = await as_user(make_client, "ravi").post("/dev/reset")
    assert anonymous.status_code == 401
    assert engineer.status_code == 403
    assert engineer.json()["code"] == "forbidden"


async def test_reset_clears_counters_keeps_accounts_and_the_audit_log_with_its_own_entry(
    seeded: httpx.AsyncClient, make_client: Clients, database: Database
) -> None:
    async with database.sessions() as session, session.begin():
        await next_customer_number(session)
    response = await as_user(make_client, "asha").post("/dev/reset")
    assert response.status_code == 200
    async with database.sessions() as session:
        assert (await session.execute(select(func.count()).select_from(Counter))).scalar_one() == 0
        entry = (await session.execute(select(AuditLog).where(AuditLog.action == "dev_reset"))).scalar_one()
        assert (await session.execute(select(func.count()).select_from(User))).scalar_one() == 2
    assert entry.actor_label == "Asha, admin"


@pytest.mark.parametrize("environment", ["staging", "production"])
async def test_the_development_tools_do_not_exist_outside_development(
    make_client: Clients, database: Database, environment: str
) -> None:
    client = make_client(environment)
    assert (await client.post("/dev/seed")).status_code == 404
    assert (await client.post("/dev/reset")).status_code == 404
    paths = create_app(settings_for(environment), database).openapi()["paths"]
    assert "/store/batch" in paths
    assert not [p for p in paths if p.startswith("/dev") or p == "/store/reset"]


async def _secure_admin(make_client: Clients, database: Database, environment: str) -> httpx.AsyncClient:
    """An Admin signed in outside development, where the cookie is sent over HTTPS only."""
    await make_user(database, "admin@test.com", "admin")
    admin = make_client(environment)
    admin.base_url = httpx.URL("https://test")
    assert (await login(admin, "admin@test.com", PASSWORD)).status_code == 200
    return admin


@pytest.mark.parametrize("environment", ["staging", "production"])
async def test_nobody_can_reset_the_data_outside_development(
    make_client: Clients, database: Database, environment: str
) -> None:
    admin = await _secure_admin(make_client, database, environment)
    project = await create_project(admin, "PRJ-2026-0042", "Acme Ltd")
    customer = (await admin.get("/store/customers")).json()[0]["id"]

    # answered like any name that is not a route: GET /store/{store} has the same shape, so "method not allowed"
    reset, unknown = await admin.post("/store/reset"), await admin.post("/store/no-such-route")
    assert reset.status_code == unknown.status_code == 405
    for store, key in (("projects", project), ("customers", customer), ("sites", customer), ("rules", "current")):
        refused = await admin.post("/store/batch", json={"ops": [{"op": "delete", "store": store, "id": key}]})
        assert refused.status_code == 403, store
    assert [p["id"] for p in (await admin.get("/store/projects")).json()] == [project]

    # the permission is not held either, although the database has a row for it
    assert "reset_data" not in (await admin.get("/me")).json()["actions"]
    assert all("reset_data" not in r["actions"] for r in (await admin.get("/roles")).json())


async def test_an_admin_can_reset_the_data_in_development(make_client: Clients, database: Database) -> None:
    await make_user(database, "admin@test.com", "admin")
    admin = await signed_in(make_client, "admin@test.com")
    await create_project(admin, "PRJ-2026-0042", "Acme Ltd")
    assert "reset_data" in (await admin.get("/me")).json()["actions"]
    assert (await admin.post("/store/reset")).status_code == 204
    assert (await admin.get("/store/projects")).json() == []


@pytest.mark.parametrize("environment", ["staging", "production"])
async def test_the_stand_in_header_is_refused_outside_development(
    seeded: httpx.AsyncClient, make_client: Clients, environment: str
) -> None:
    response = await make_client(environment, **{"X-Dev-User": "asha"}).get("/me")
    assert response.status_code == 401
    assert response.json()["code"] == "dev_header_not_allowed"


async def test_outside_development_nobody_is_signed_in_at_all(seeded: httpx.AsyncClient, make_client: Clients) -> None:
    response = await make_client("production").get("/me")
    assert response.status_code == 401
    assert response.json()["code"] == "not_signed_in"


async def test_documentation_pages_are_development_only(make_client: Clients) -> None:
    assert (await make_client("development").get("/docs")).status_code == 200
    assert (await make_client("production").get("/docs")).status_code == 404

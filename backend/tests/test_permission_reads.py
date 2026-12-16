"""A request reads its role's permissions once, and the next request reads them again."""

from sqlalchemy import delete

from app.db import Database
from app.models import RoleAction
from tests.conftest import Clients
from tests.test_accounts_and_access import create_project, make_user, signed_in
from tests.test_file_bytes import statements


async def test_permissions_are_read_once_a_request_and_never_kept_for_the_next(
    database: Database, make_client: Clients
) -> None:
    await make_user(database, "boss@test.com", "admin", name="Boss")
    admin = await signed_in(make_client, "boss@test.com")
    await create_project(admin, "PRJ-2026-0042", "Acme Ltd")

    for _ in range(2):
        with statements(database) as seen:
            assert (await admin.get("/store/projects")).status_code == 200
        assert len([s for s in seen if "FROM role_actions" in s]) == 1

    # a permission taken away counts from the very next request
    async with database.sessions() as session, session.begin():
        await session.execute(delete(RoleAction).where(RoleAction.action == "view_all_projects"))
    assert (await admin.get("/store/projects")).status_code == 403

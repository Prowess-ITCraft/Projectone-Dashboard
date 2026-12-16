"""Listing never reads file bytes: a checklist with its evidence, the lookup sheet and the file records need only
names, sizes and ids. The bytes are read when a file is opened or downloaded, and then only there."""

import base64
from collections.abc import Iterator
from contextlib import contextmanager

from sqlalchemy import event

from app.db import Database
from tests.conftest import Clients
from tests.test_lookups import PNG, Office, seed, server_definition
from tests.test_lookups import office as office

BYTES = "stored_files.content"


@contextmanager
def statements(database: Database) -> Iterator[list[str]]:
    """Every SQL statement run while inside."""
    seen: list[str] = []

    def note(conn: object, cursor: object, statement: str, *rest: object) -> None:
        seen.append(statement)

    event.listen(database.engine.sync_engine, "before_cursor_execute", note)
    try:
        yield seen
    finally:
        event.remove(database.engine.sync_engine, "before_cursor_execute", note)


def reads_bytes(seen: list[str]) -> bool:
    return any(s.lstrip().upper().startswith("SELECT") and BYTES in s for s in seen)


async def test_listings_read_names_and_sizes_but_never_the_bytes(
    office: Office, database: Database, make_client: Clients
) -> None:
    await seed(database, server_definition(5))
    await office.checklist()
    assert (await office.upload()).status_code == 201
    await office.finish((await office.steps())[0]["id"])  # attaches a.png to the first step
    eng = office.eng["first"]
    base = f"/projects/{office.project}/checklist"

    with statements(database) as seen:
        for client in (office.admin, eng):
            listed = (await client.get(base)).json()["steps"][0]["evidence"]
            assert listed and all(f["name"] == "a.png" and f["size"] > 0 for f in listed)
            assert (await client.get(f"/projects/{office.project}/lookups/domain")).json()["lookup"]["file_name"]
        assert (await eng.get(f"/projects/{office.project}/work")).status_code == 200
        files = (await office.admin.get("/store/files")).json()
        assert (await office.admin.get(f"/store/files/{files[0]['id']}")).status_code == 200
    assert seen and not reads_bytes(seen)

    content = base64.b64decode(PNG)
    with statements(database) as seen:
        opened = await eng.get(f"{base}/evidence/{listed[0]['id']}/view")
    assert opened.status_code == 200 and opened.content == content
    assert reads_bytes(seen)
    saved = await office.admin.get(f"{base}/evidence/{listed[0]['id']}/content")
    assert saved.status_code == 200 and saved.content == content
    with statements(database) as seen:
        stored = [(await office.admin.get(f"/store/files/{f['id']}/content")).content for f in files]
    assert content in stored and reads_bytes(seen)

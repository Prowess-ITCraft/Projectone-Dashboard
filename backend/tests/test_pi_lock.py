"""The PI or PO a project was made from cannot be removed once the project exists. A duplicate waiting for a decision,
a replaced document and the other document types can still be removed."""

import uuid
from typing import Any

import httpx

from app.db import Database
from tests.conftest import Clients
from tests.test_accounts_and_access import create_project, make_user, signed_in


async def put_document(admin: httpx.AsyncClient, project: str, **fields: Any) -> str:
    doc_id = str(uuid.uuid4())
    data = {"id": doc_id, "projectId": project, "type": "pi", "number": "PI/1", "active": True, **fields}
    response = await admin.post(
        "/store/batch", json={"ops": [{"op": "put", "store": "documents", "id": doc_id, "data": data}]}
    )
    assert response.status_code == 204, response.text
    return doc_id


async def remove(admin: httpx.AsyncClient, doc_id: str) -> httpx.Response:
    return await admin.post("/store/batch", json={"ops": [{"op": "delete", "store": "documents", "id": doc_id}]})


async def exists(admin: httpx.AsyncClient, doc_id: str) -> bool:
    return (await admin.get(f"/store/documents/{doc_id}")).status_code == 200


async def test_the_active_pi_and_po_are_refused_with_pi_locked_and_stay_stored(
    make_client: Clients, database: Database
) -> None:
    await make_user(database, "boss@test.com", "admin", name="Boss")
    admin = await signed_in(make_client, "boss@test.com")
    project = await create_project(admin, "PRJ-2026-0001", "Acme Ltd")
    for kind in ("pi", "po"):
        doc_id = await put_document(admin, project, type=kind)
        refused = await remove(admin, doc_id)
        assert refused.status_code == 409
        assert refused.json()["code"] == "pi_locked"
        assert refused.json()["message"] == "The PI cannot be removed after the project is created."
        assert await exists(admin, doc_id)


async def test_a_refused_removal_in_a_batch_saves_none_of_it(make_client: Clients, database: Database) -> None:
    await make_user(database, "boss@test.com", "admin", name="Boss")
    admin = await signed_in(make_client, "boss@test.com")
    project = await create_project(admin, "PRJ-2026-0001", "Acme Ltd")
    locked = await put_document(admin, project)
    other = await put_document(admin, project, type="prismsuite")
    ops = [{"op": "delete", "store": "documents", "id": other}, {"op": "delete", "store": "documents", "id": locked}]
    assert (await admin.post("/store/batch", json={"ops": ops})).status_code == 409
    assert await exists(admin, other) and await exists(admin, locked)


async def test_other_documents_can_still_be_removed(make_client: Clients, database: Database) -> None:
    await make_user(database, "boss@test.com", "admin", name="Boss")
    admin = await signed_in(make_client, "boss@test.com")
    project = await create_project(admin, "PRJ-2026-0001", "Acme Ltd")
    waiting = await put_document(admin, project, active=False, pendingDuplicate=True)
    replaced = await put_document(admin, project, active=False)
    prismsuite = await put_document(admin, project, type="prismsuite")
    for doc_id in (waiting, replaced, prismsuite):
        assert (await remove(admin, doc_id)).status_code == 204
        assert not await exists(admin, doc_id)


async def test_a_pi_can_still_be_changed_and_replaced(make_client: Clients, database: Database) -> None:
    await make_user(database, "boss@test.com", "admin", name="Boss")
    admin = await signed_in(make_client, "boss@test.com")
    project = await create_project(admin, "PRJ-2026-0001", "Acme Ltd")
    doc_id = await put_document(admin, project)
    data = {"id": doc_id, "projectId": project, "type": "pi", "number": "PI/1", "active": False, "supersededBy": "x"}
    response = await admin.post(
        "/store/batch", json={"ops": [{"op": "put", "store": "documents", "id": doc_id, "data": data}]}
    )
    assert response.status_code == 204

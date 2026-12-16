"""Larger answers are compressed for a browser that accepts it; small ones and files are sent as they are."""

import base64
import uuid

from app.db import Database
from tests.conftest import Clients
from tests.test_accounts_and_access import create_project, make_user, signed_in

GZIP = {"Accept-Encoding": "gzip"}
PDF = b"%PDF-1.4\n" + b"0" * 5000


async def test_large_json_is_compressed_and_small_answers_and_files_are_not(
    database: Database, make_client: Clients
) -> None:
    await make_user(database, "boss@test.com", "admin", name="Boss")
    admin = await signed_in(make_client, "boss@test.com")
    project = await create_project(admin, "PRJ-2026-0042", "Acme Ltd")
    file_id = str(uuid.uuid4())
    record = {"id": file_id, "projectId": project, "name": "order.pdf", "type": "application/pdf"}
    data = record | {"content": base64.b64encode(PDF).decode()}
    ops = [{"op": "put", "store": "files", "id": file_id, "data": data}]
    ops += [
        {
            "op": "put",
            "store": "lines",
            "id": str(uuid.uuid4()),
            "data": {"projectId": project, "title": "Invented line " * 20},
        }
        for _ in range(20)
    ]
    assert (await admin.post("/store/batch", json={"ops": ops})).status_code == 204

    listed = await admin.get("/store/lines", headers=GZIP)
    assert listed.headers["content-encoding"] == "gzip" and len(listed.json()) == 20
    assert int(listed.headers["content-length"]) < len(listed.content) / 3

    small = await admin.get("/me", headers=GZIP)
    assert small.status_code == 200 and "content-encoding" not in small.headers

    file = await admin.get(f"/store/files/{file_id}/content", headers=GZIP)
    assert file.content == PDF and "content-encoding" not in file.headers
    assert file.headers["content-type"] == "application/pdf"

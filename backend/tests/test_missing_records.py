"""A shared record that was never saved is an empty answer; anything else that is missing is still not found."""

import uuid

from app.db import Database
from tests.conftest import Clients
from tests.test_accounts_and_access import make_user, signed_in


async def test_unsaved_rules_and_checklist_are_empty_and_other_missing_records_are_not_found(
    database: Database, make_client: Clients
) -> None:
    await make_user(database, "boss@test.com", "admin", name="Boss")
    admin = await signed_in(make_client, "boss@test.com")

    for store in ("rules", "checklist"):
        answer = await admin.get(f"/store/{store}/current")
        assert answer.status_code == 200 and answer.json() is None, store

    for store in ("customers", "sites", "projects", "files", "documents", "lines", "modules", "entitlements"):
        assert (await admin.get(f"/store/{store}/{uuid.uuid4()}")).status_code == 404, store
    assert (await admin.get(f"/store/files/{uuid.uuid4()}/content")).status_code == 404
    assert (await admin.get("/store/nothing/current")).status_code == 404

    saved = {"op": "put", "store": "rules", "id": "current", "data": {"rules": []}}
    assert (await admin.post("/store/batch", json={"ops": [saved]})).status_code == 204
    assert (await admin.get("/store/rules/current")).json() == {"rules": []}

    # an engineer is refused as before, saved or not
    await make_user(database, "eng@test.com", "engineer", name="Eng")
    engineer = await signed_in(make_client, "eng@test.com")
    for path in ("/store/rules/current", "/store/checklist/current"):
        assert (await engineer.get(path)).status_code == 403, path

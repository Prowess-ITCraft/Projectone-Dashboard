"""The size limits of uploads: each field takes the largest allowed file and no more, and the web server's limits
(frontend/nginx/projectone.conf) leave room for it."""

import base64
import re
from pathlib import Path

import pytest
from pydantic import ValidationError

from app.config import EVIDENCE_CEILING_MB, Settings
from app.domain import lookup
from app.domain.encoding import MIB, encoded_length, megabytes_of
from app.schemas.common import EvidenceIn, LookupIn
from app.services.store import MAX_FILE_BYTES
from tests.test_lookups import Office
from tests.test_lookups import office as office

NGINX = Path(__file__).resolve().parents[2] / "frontend" / "nginx" / "projectone.conf"
EVIDENCE_BYTES = EVIDENCE_CEILING_MB * MIB


@pytest.mark.parametrize("size", [0, 1, 2, 3, 4, 1000, 1001])
def test_the_encoded_length_is_what_base64_makes(size: int) -> None:
    assert encoded_length(size) == len(base64.b64encode(b"0" * size))


@pytest.mark.parametrize(("model", "size"), [(EvidenceIn, EVIDENCE_BYTES), (LookupIn, lookup.MAX_BYTES)])
def test_a_field_takes_the_largest_file_and_no_more(model: type[EvidenceIn | LookupIn], size: int) -> None:
    longest = encoded_length(size)
    assert megabytes_of(longest) == size // MIB
    model(name="a", content="A" * longest)
    with pytest.raises(ValidationError):
        model(name="a", content="A" * (longest + 1))


def test_the_evidence_setting_can_be_lowered_but_not_raised() -> None:
    assert Settings(evidence_max_mb=1).evidence_max_bytes == MIB
    with pytest.raises(ValidationError):
        Settings(evidence_max_mb=EVIDENCE_CEILING_MB + 1)


async def test_a_file_over_the_limit_is_refused_with_the_limit_in_the_message(office: Office) -> None:
    sheet = {"name": "a.xlsx", "content": "A" * (encoded_length(lookup.MAX_BYTES) + 4)}
    evidence = {"name": "a.png", "content": "A" * (encoded_length(EVIDENCE_BYTES) + 4)}
    step = f"/projects/{office.project}/checklist/steps/{office.project}/evidence"
    document = {"projectId": office.project, "name": "a.pdf", "content": "A" * (encoded_length(MAX_FILE_BYTES) + 4)}
    batch = {"ops": [{"op": "put", "store": "files", "id": office.project, "data": document}]}
    for path, body, limit in ((office.url(), sheet, 5), (step, evidence, 10), ("/store/batch", batch, 25)):
        response = await office.admin.post(path, json=body)
        assert response.status_code == 413, path
        assert response.json()["code"] == "file_too_large"
        assert response.json()["message"] == f"This file is larger than {limit} MB."


@pytest.mark.parametrize(
    ("path", "size"),
    [
        ("/api/store/batch", MAX_FILE_BYTES),
        ("/api/projects/p/checklist/steps/s/evidence", EVIDENCE_BYTES),
        ("/api/projects/p/lookups/domain", lookup.MAX_BYTES),
        ("/api/projects/p/lookups/domain/preview", lookup.MAX_BYTES),
        ("/api/projects/p/lookups/firewall_policy", lookup.MAX_BYTES),
        ("/api/projects/p/lookups/firewall_policy/preview", lookup.MAX_BYTES),
    ],
)
def test_the_web_server_has_room_for_the_largest_file_and_asks_who_is_signed_in(path: str, size: int) -> None:
    blocks = re.findall(r"location (=|~) (\S+) \{(.*?)\n    \}", NGINX.read_text(encoding="utf-8"), re.DOTALL)
    found = [body for how, where, body in blocks if (where == path if how == "=" else re.search(where, path))]
    assert len(found) == 1
    allowed = re.search(r"client_max_body_size (\d+)m;", found[0])
    assert allowed and "auth_request /_session;" in found[0]
    # room for the names and the other records sent with it, but not for a much larger file
    room = int(allowed[1]) * MIB - encoded_length(size)
    assert 256 * 1024 < room < 4 * MIB

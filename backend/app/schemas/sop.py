import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel


class SopSetOut(BaseModel):
    id: uuid.UUID
    key: str
    name: str
    module_type: str | None
    work_type: str
    created_at: datetime


class SopVersionOut(BaseModel):
    id: uuid.UUID
    sop_set_id: uuid.UUID
    version: int
    status: str
    published_at: datetime | None
    published_by: uuid.UUID | None


class SopStepOut(BaseModel):
    id: uuid.UUID
    version_id: uuid.UUID
    phase: str
    position: int
    title: str
    instructions: str
    evidence_required: bool
    evidence_hint: str
    params: dict[str, Any]

"""SOP step sets: a set has versions, a version has steps. A project's checklist is a copy of a published version
made when the checklist is generated (ADR 0007), so nothing here is read while a project runs."""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import Boolean, CheckConstraint, DateTime, ForeignKey, Index, Integer, String, Text, Uuid, func, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class SopSet(Base):
    """module_type NULL is the general set for its work type."""

    __tablename__ = "sop_sets"
    __table_args__ = (
        CheckConstraint("work_type IN ('new', 'existing')", name="known_work_type"),
        Index("ix_sop_sets_module_type_work_type", "module_type", "work_type"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    key: Mapped[str] = mapped_column(String(80), unique=True)
    name: Mapped[str] = mapped_column(String(200))
    module_type: Mapped[str | None] = mapped_column(String(80), nullable=True)
    work_type: Mapped[str] = mapped_column(String(20))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class SopVersion(Base):
    __tablename__ = "sop_versions"
    __table_args__ = (
        CheckConstraint("status IN ('draft', 'published')", name="known_status"),
        Index("uq_sop_versions_set_version", "sop_set_id", "version", unique=True),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    sop_set_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("sop_sets.id", ondelete="CASCADE"))
    version: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(20), default="draft", server_default="draft")
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    published_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"), nullable=True)


class SopStep(Base):
    __tablename__ = "sop_steps"
    __table_args__ = (
        CheckConstraint("phase IN ('installation', 'configuration')", name="known_phase"),
        Index("ix_sop_steps_version_id", "version_id", "phase", "position"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    version_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("sop_versions.id", ondelete="CASCADE"))
    phase: Mapped[str] = mapped_column(String(20))
    position: Mapped[int] = mapped_column(Integer)
    title: Mapped[str] = mapped_column(String(300))
    instructions: Mapped[str] = mapped_column(Text, default="", server_default="")
    evidence_required: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true")
    evidence_hint: Mapped[str] = mapped_column(Text, default="", server_default="")
    params: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict, server_default=text("'{}'::jsonb"))

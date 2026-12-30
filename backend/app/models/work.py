"""Customers, sites, projects and everything stored per project.

Customers, sites and projects have their own tables with the columns the server filters and joins on; the rest of
each record, as the frontend writes it, is kept in `data`. Documents, order lines, modules and entitlements are
project records: one table keyed by (store, id) and tied to a project, so access by assignment is one join. Their
rules still run in the frontend's data layer for now (ADR 0005); the server decides who may read and write them.
"""

import uuid
from datetime import date, datetime
from typing import Any

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Identity,
    Index,
    Integer,
    LargeBinary,
    SmallInteger,
    String,
    Text,
    Uuid,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base

PROJECT_RECORD_STORES = ("documents", "lines", "modules", "entitlements")


class Customer(Base):
    __tablename__ = "customers"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True)
    number: Mapped[str] = mapped_column(String(20), unique=True)
    name: Mapped[str] = mapped_column(String(300))
    gstin: Mapped[str | None] = mapped_column(String(15), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    data: Mapped[dict[str, Any]] = mapped_column(JSONB)


class Site(Base):
    """A customer's branch or site. A project covers zero or more of them."""

    __tablename__ = "sites"
    __table_args__ = (Index("ix_sites_customer_id", "customer_id"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True)
    customer_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("customers.id", ondelete="CASCADE"))
    name: Mapped[str] = mapped_column(String(300))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    data: Mapped[dict[str, Any]] = mapped_column(JSONB)


class Project(Base):
    __tablename__ = "projects"
    __table_args__ = (Index("ix_projects_customer_id", "customer_id"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True)
    number: Mapped[str] = mapped_column(String(20), unique=True)
    customer_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("customers.id"))
    status: Mapped[str] = mapped_column(String(20))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    data: Mapped[dict[str, Any]] = mapped_column(JSONB)


class ProjectRecord(Base):
    __tablename__ = "project_records"
    __table_args__ = (
        CheckConstraint(f"store IN ({', '.join(repr(s) for s in PROJECT_RECORD_STORES)})", name="known_store"),
        Index("ix_project_records_project_id", "project_id", "store"),
    )

    store: Mapped[str] = mapped_column(String(40), primary_key=True)
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"))
    data: Mapped[dict[str, Any]] = mapped_column(JSONB)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    # the order records were added in, kept through every update: the order the screens show modules in
    seq: Mapped[int] = mapped_column(BigInteger, Identity())


class StoredFile(Base):
    """An uploaded original (PDF, Word or Excel). Kept in the database until an object store arrives."""

    __tablename__ = "stored_files"
    __table_args__ = (Index("ix_stored_files_project_id", "project_id"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True)
    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"))
    name: Mapped[str] = mapped_column(String(300))
    media_type: Mapped[str] = mapped_column(String(120))
    size: Mapped[int] = mapped_column(BigInteger)
    sha256: Mapped[str] = mapped_column(String(64))
    # never read with the row: a listing needs only names, sizes and ids. Where a file is opened or downloaded the
    # query asks for it with `undefer`; reading it anywhere else raises instead of quietly loading megabytes
    content: Mapped[bytes] = mapped_column(LargeBinary, deferred=True, deferred_raiseload=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class AppRecord(Base):
    """Shared records that belong to no project: the classification rules and the component checklist pages."""

    __tablename__ = "app_records"

    store: Mapped[str] = mapped_column(String(40), primary_key=True)
    id: Mapped[str] = mapped_column(String(80), primary_key=True)
    data: Mapped[dict[str, Any]] = mapped_column(JSONB)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class ProjectAssignment(Base):
    """An engineer is on a project from `assigned_at` until `removed_at`. A row is never deleted, so the history of who
    worked on a project stays. An ended row with `handed_over_to` set is a handover (view-only access while the project
    is not closed or cancelled); without it, a removal (no access). This table means project membership only:
    assigning a single checklist step later is a separate table that points at a step and requires an active row
    here."""

    __tablename__ = "project_assignments"
    __table_args__ = (
        Index(
            "uq_project_assignments_active",
            "project_id",
            "engineer_id",
            unique=True,
            postgresql_where=text("removed_at IS NULL"),
        ),
        Index("ix_project_assignments_engineer_id", "engineer_id"),
        CheckConstraint("handed_over_to IS NULL OR removed_at IS NOT NULL", name="handover_is_ended"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"))
    engineer_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    assigned_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    assigned_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    removed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    removed_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    # set only when the Admin reassigned the project: the engineer then keeps view-only access. Empty on a plain
    # removal, which means no access. No ON DELETE action, so a deleted user cannot turn a handover into a removal.
    handed_over_to: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"), nullable=True)


class ProjectLookup(Base):
    """One uploaded lookup sheet of a project: the original file and the table read from it. The current table is the
    highest version; older versions are kept and never shown."""

    __tablename__ = "project_lookups"
    __table_args__ = (
        Index("uq_project_lookups_project_id_kind_version", "project_id", "kind", "version", unique=True),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"))
    kind: Mapped[str] = mapped_column(String(40), default="domain", server_default="domain")
    version: Mapped[int] = mapped_column(Integer)
    file_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("stored_files.id"))
    parsed: Mapped[dict[str, Any]] = mapped_column(JSONB)
    warnings: Mapped[list[dict[str, str]]] = mapped_column(JSONB)
    uploaded_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    uploaded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Notification(Base):
    """An in-app alert for one user. No email or text message is sent."""

    __tablename__ = "notifications"
    __table_args__ = (Index("ix_notifications_user_id_created_at", "user_id", "created_at"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    type: Mapped[str] = mapped_column(String(40))
    title: Mapped[str] = mapped_column(String(200))
    message: Mapped[str] = mapped_column(Text)
    project_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("projects.id", ondelete="SET NULL"), nullable=True)
    is_read: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class ProjectChecklist(Base):
    """One checklist of a project: for one module, or for the whole project (`module_ref` NULL). It is a `draft` the
    Admin edits, then `published` for the engineers (ADR 0008). `module_ref` is the module's id in the record store; it
    is text and not a foreign key, because modules are records in `project_records`."""

    __tablename__ = "project_checklists"
    __table_args__ = (
        CheckConstraint("work_type IN ('new', 'existing')", name="known_work_type"),
        CheckConstraint("status IN ('draft', 'published')", name="known_status"),
        # NULL is never equal to NULL in a unique index, so the whole-project checklist needs an index of its own
        Index(
            "uq_project_checklists_module",
            "project_id",
            "module_ref",
            unique=True,
            postgresql_where=text("module_ref IS NOT NULL"),
        ),
        Index(
            "uq_project_checklists_whole_project",
            "project_id",
            unique=True,
            postgresql_where=text("module_ref IS NULL"),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"))
    module_ref: Mapped[str | None] = mapped_column(String(80), nullable=True)
    module_type: Mapped[str | None] = mapped_column(String(80), nullable=True)
    work_type: Mapped[str] = mapped_column(String(20))
    status: Mapped[str] = mapped_column(String(20), default="draft", server_default="draft")
    sop_version_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("sop_versions.id", ondelete="SET NULL"), nullable=True
    )
    # what the Admin chose when generating, for example {"hyper_v": true}; empty when the SOP asked nothing
    options: Mapped[dict[str, bool]] = mapped_column(JSONB, default=dict, server_default=text("'{}'::jsonb"))
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    published_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    # when the Admins were told that every step is completed or skipped; they are told once
    ready_alerted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class ChecklistStep(Base):
    """One step of a project's checklist. The table starts empty: steps are added once they are defined, and the
    screen already shows them in their phase with these columns."""

    __tablename__ = "checklist_steps"
    __table_args__ = (
        CheckConstraint("phase IN ('installation', 'configuration')", name="known_phase"),
        CheckConstraint("progress BETWEEN 0 AND 100", name="progress_percent"),
        CheckConstraint(
            "(added_by IS NULL) = (added_at IS NULL) AND (added_by IS NULL) = (add_reason IS NULL)",
            name="added_all_or_none",
        ),
        CheckConstraint(
            "(skipped_by IS NULL) = (skipped_at IS NULL) AND (skipped_by IS NULL) = (skip_reason IS NULL)",
            name="skipped_all_or_none",
        ),
        CheckConstraint("skipped_at IS NULL OR state = 'complete'", name="skipped_is_complete"),
        CheckConstraint("state IN ('pending', 'awaiting_evidence', 'complete')", name="known_state"),
        CheckConstraint("review_status IN ('waiting', 'approved', 'sent_back')", name="known_review_status"),
        # a finished step is always waiting or approved, and an unfinished one never is
        CheckConstraint(
            "(state = 'complete') = (review_status IS NOT NULL AND review_status <> 'sent_back')",
            name="review_matches_state",
        ),
        CheckConstraint("attempt >= 1", name="attempt_from_one"),
        Index("ix_checklist_steps_project_id", "project_id", "phase", "position"),
        Index("ix_checklist_steps_checklist_id", "checklist_id", "phase", "position"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"))
    checklist_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("project_checklists.id", ondelete="CASCADE"))
    phase: Mapped[str] = mapped_column(String(20))
    position: Mapped[int] = mapped_column(Integer)
    title: Mapped[str] = mapped_column(String(300))
    done: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    # pending -> awaiting_evidence -> complete; `done` is true exactly when the state is complete
    state: Mapped[str] = mapped_column(String(20), default="pending", server_default="pending")
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    # values the engineer enters on particular steps; which steps ask for them is read from the SOP (step settings)
    server_name: Mapped[str | None] = mapped_column(String(100), nullable=True)
    # a skipped step is `complete` and has these three
    skipped_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    skipped_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    skip_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    start_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    end_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    progress: Mapped[int] = mapped_column(SmallInteger, default=0, server_default="0")
    # copied from the SOP at generation time; manual steps leave both ids empty (ADR 0007)
    sop_version_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("sop_versions.id", ondelete="SET NULL"), nullable=True
    )
    sop_step_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("sop_steps.id", ondelete="SET NULL"), nullable=True
    )
    evidence_required: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true")
    evidence_hint: Mapped[str] = mapped_column(Text, default="", server_default="")
    # what the engineer answered on the step (checked against the SOP's fields, fixed once the step is complete)
    answers: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict, server_default=text("'{}'::jsonb"))
    # copied from the SOP step at generation; only the server reconfiguration set has them (see domain/reconfiguration)
    step_key: Mapped[str | None] = mapped_column(String(40), nullable=True)
    path_group: Mapped[str | None] = mapped_column(String(40), nullable=True)
    # worked out by the server from the answers: a step that does not apply is hidden and not counted; a blocked step
    # is shown with its reason and refuses every write
    applies: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true")
    blocked_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    # a step an engineer added to a published checklist: who, when and why, all set together; empty on a standard step
    added_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    added_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    add_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    instructions: Mapped[str] = mapped_column(Text, default="", server_default="")
    # the Admin's review: empty until the step is first finished, then waiting, approved or sent_back (ADR 0014)
    review_status: Mapped[str | None] = mapped_column(String(20), nullable=True)
    # which try at the step this is: 1, and one more each time it is sent back
    attempt: Mapped[int] = mapped_column(Integer, default=1, server_default="1")


class ChecklistEvidence(Base):
    """A file an engineer attached to a step. The bytes are in `stored_files`; this row links them to the step and
    records who uploaded them and when."""

    __tablename__ = "checklist_evidence"
    __table_args__ = (Index("ix_checklist_evidence_step_id", "step_id"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    step_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("checklist_steps.id", ondelete="CASCADE"))
    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"))
    file_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("stored_files.id", ondelete="CASCADE"))
    slot: Mapped[str | None] = mapped_column(String(40), nullable=True)  # which required evidence field
    # the try it was uploaded for; files of an earlier try are history and no longer count
    attempt: Mapped[int] = mapped_column(Integer, default=1, server_default="1")
    uploaded_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    uploaded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class ChecklistComment(Base):
    """A comment on a step. Comments are only ever added: no route edits or deletes one."""

    __tablename__ = "checklist_comments"
    __table_args__ = (Index("ix_checklist_comments_step_id", "step_id", "created_at"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    step_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("checklist_steps.id", ondelete="CASCADE"))
    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"))
    author_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    body: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class ChecklistReview(Base):
    """One decision of an Admin on a step: approved, sent back, or an approval undone. Rows are only ever added. Each
    keeps what was decided on (who finished or skipped that try, when, the answers), because the step itself is cleared
    when it is sent back."""

    __tablename__ = "checklist_reviews"
    __table_args__ = (
        CheckConstraint("decision IN ('approved', 'sent_back', 'approval_undone')", name="known_decision"),
        CheckConstraint("decision = 'approved' OR reason IS NOT NULL", name="reason_given"),
        Index("ix_checklist_reviews_step_id", "step_id", "decided_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    step_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("checklist_steps.id", ondelete="CASCADE"))
    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"))
    attempt: Mapped[int] = mapped_column(Integer)
    decision: Mapped[str] = mapped_column(String(20))
    reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    decided_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    decided_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    # the work that was decided on
    submitted_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    skip_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    server_name: Mapped[str | None] = mapped_column(String(100), nullable=True)
    answers: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict, server_default=text("'{}'::jsonb"))

"""Evidence review: an Admin approves finished steps or sends them back

Revision ID: 0017
Revises: 0016

Every step that is already completed or skipped becomes "waiting", whatever the state of its project. No alert is
sent for them. `attempt` counts the tries at a step, and evidence belongs to the try it was uploaded for.
`checklist_reviews` keeps every decision. The Admin role gets the new action `review_checklist` (roles are data in
role_actions). Downgrading forgets every decision; a step that was sent back stays open, and the files of its earlier
tries become ordinary evidence of the step again.
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0017"
down_revision = "0016"
branch_labels = None
depends_on = None

ADMIN_ADDED = ("review_checklist",)


def upgrade() -> None:
    op.add_column("checklist_steps", sa.Column("review_status", sa.String(20), nullable=True))
    op.add_column("checklist_steps", sa.Column("attempt", sa.Integer(), nullable=False, server_default="1"))
    op.add_column("checklist_evidence", sa.Column("attempt", sa.Integer(), nullable=False, server_default="1"))
    op.add_column("project_checklists", sa.Column("ready_alerted_at", sa.DateTime(timezone=True), nullable=True))
    op.execute("UPDATE checklist_steps SET review_status = 'waiting' WHERE state = 'complete'")
    op.create_check_constraint(
        "known_review_status",
        "checklist_steps",
        "review_status IN ('waiting', 'approved', 'sent_back')",
    )
    op.create_check_constraint(
        "review_matches_state",
        "checklist_steps",
        "(state = 'complete') = (review_status IS NOT NULL AND review_status <> 'sent_back')",
    )
    op.create_check_constraint("attempt_from_one", "checklist_steps", "attempt >= 1")
    op.create_table(
        "checklist_reviews",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("step_id", sa.Uuid(), sa.ForeignKey("checklist_steps.id", ondelete="CASCADE"), nullable=False),
        sa.Column("project_id", sa.Uuid(), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("attempt", sa.Integer(), nullable=False),
        sa.Column("decision", sa.String(20), nullable=False),
        sa.Column("reason", sa.Text(), nullable=True),
        sa.Column("decided_by", sa.Uuid(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("decided_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("submitted_by", sa.Uuid(), sa.ForeignKey("users.id"), nullable=True),
        sa.Column("submitted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("skip_reason", sa.Text(), nullable=True),
        sa.Column("server_name", sa.String(100), nullable=True),
        sa.Column("answers", JSONB(), server_default=sa.text("'{}'::jsonb"), nullable=False),
        sa.CheckConstraint("decision IN ('approved', 'sent_back', 'approval_undone')", name="known_decision"),
        sa.CheckConstraint("decision = 'approved' OR reason IS NOT NULL", name="reason_given"),
    )
    op.create_index("ix_checklist_reviews_step_id", "checklist_reviews", ["step_id", "decided_at"])
    op.bulk_insert(
        sa.table("role_actions", sa.column("role_key", sa.String), sa.column("action", sa.String)),
        [{"role_key": "admin", "action": a} for a in ADMIN_ADDED],
    )


def downgrade() -> None:
    op.execute("DELETE FROM role_actions WHERE action = 'review_checklist'")
    op.drop_table("checklist_reviews")
    op.drop_constraint("attempt_from_one", "checklist_steps", type_="check")
    op.drop_constraint("review_matches_state", "checklist_steps", type_="check")
    op.drop_constraint("known_review_status", "checklist_steps", type_="check")
    op.drop_column("project_checklists", "ready_alerted_at")
    op.drop_column("checklist_evidence", "attempt")
    op.drop_column("checklist_steps", "attempt")
    op.drop_column("checklist_steps", "review_status")

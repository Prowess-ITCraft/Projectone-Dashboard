"""The values an engineer enters on a server step: server name, a skip with its reason, and the evidence slot

Revision ID: 0011
Revises: 0010

A skipped step keeps the state `complete`, so the strict order and every count treat it as done; `skipped_at`,
`skipped_by` and `skip_reason` (set together, only on a complete step) mark it. `slot` says which required evidence
field a file was uploaded to; older files have none. No backfill. `skipped_by` has no ON DELETE action. Downgrading
drops the values; a skipped step then reads as an ordinary complete step.
"""

import sqlalchemy as sa
from alembic import op

revision = "0011"
down_revision = "0010"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("checklist_steps", sa.Column("server_name", sa.String(100), nullable=True))
    op.add_column("checklist_steps", sa.Column("skipped_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column(
        "checklist_steps",
        sa.Column(
            "skipped_by",
            sa.Uuid(),
            sa.ForeignKey("users.id", name="fk_checklist_steps_skipped_by_users"),
            nullable=True,
        ),
    )
    op.add_column("checklist_steps", sa.Column("skip_reason", sa.Text(), nullable=True))
    op.create_check_constraint(
        "ck_checklist_steps_skipped_all_or_none",
        "checklist_steps",
        "(skipped_by IS NULL) = (skipped_at IS NULL) AND (skipped_by IS NULL) = (skip_reason IS NULL)",
    )
    op.create_check_constraint(
        "ck_checklist_steps_skipped_is_complete", "checklist_steps", "skipped_at IS NULL OR state = 'complete'"
    )
    op.add_column("checklist_evidence", sa.Column("slot", sa.String(40), nullable=True))


def downgrade() -> None:
    op.drop_column("checklist_evidence", "slot")
    op.drop_constraint("ck_checklist_steps_skipped_is_complete", "checklist_steps", type_="check")
    op.drop_constraint("ck_checklist_steps_skipped_all_or_none", "checklist_steps", type_="check")
    op.drop_column("checklist_steps", "skip_reason")
    op.drop_constraint("fk_checklist_steps_skipped_by_users", "checklist_steps", type_="foreignkey")
    op.drop_column("checklist_steps", "skipped_by")
    op.drop_column("checklist_steps", "skipped_at")
    op.drop_column("checklist_steps", "server_name")

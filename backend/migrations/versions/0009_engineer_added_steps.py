"""Steps an engineer adds to a published checklist: who, when, why, and the add_step action

Revision ID: 0009
Revises: 0008

A step the engineer added has `added_by`, `added_at` and `add_reason` set together; a standard step has all three
empty (the check below). No backfill: every existing step stays standard. `added_by` has no ON DELETE action, so a
deleted user cannot turn an added step into a standard one. `instructions` is the step's optional how-to text.
The engineer role gets the new `add_step` action (roles are data in role_actions).
"""

import sqlalchemy as sa
from alembic import op

revision = "0009"
down_revision = "0008"
branch_labels = None
depends_on = None

ENGINEER_ADDED = ("add_step",)


def _actions() -> sa.TableClause:
    return sa.table("role_actions", sa.column("role_key", sa.String), sa.column("action", sa.String))


def upgrade() -> None:
    op.add_column(
        "checklist_steps",
        sa.Column(
            "added_by", sa.Uuid(), sa.ForeignKey("users.id", name="fk_checklist_steps_added_by_users"), nullable=True
        ),
    )
    op.add_column("checklist_steps", sa.Column("added_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("checklist_steps", sa.Column("add_reason", sa.Text(), nullable=True))
    op.add_column("checklist_steps", sa.Column("instructions", sa.Text(), nullable=False, server_default=""))
    op.create_check_constraint(
        "ck_checklist_steps_added_all_or_none",
        "checklist_steps",
        "(added_by IS NULL) = (added_at IS NULL) AND (added_by IS NULL) = (add_reason IS NULL)",
    )
    op.bulk_insert(_actions(), [{"role_key": "engineer", "action": a} for a in ENGINEER_ADDED])


def downgrade() -> None:
    op.execute("DELETE FROM role_actions WHERE role_key = 'engineer' AND action = 'add_step'")
    op.drop_constraint("ck_checklist_steps_added_all_or_none", "checklist_steps", type_="check")
    op.drop_column("checklist_steps", "instructions")
    op.drop_column("checklist_steps", "add_reason")
    op.drop_column("checklist_steps", "added_at")
    op.drop_constraint("fk_checklist_steps_added_by_users", "checklist_steps", type_="foreignkey")
    op.drop_column("checklist_steps", "added_by")

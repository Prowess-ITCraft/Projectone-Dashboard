"""An assignment can end as a handover: the engineer keeps view-only access

Revision ID: 0008
Revises: 0007

`handed_over_to` is set only when the Admin reassigns a project; a plain removal leaves it empty and still means no
access. No backfill: every existing ended row keeps its meaning (removed). The foreign key has no ON DELETE action, so
deleting a user can never silently turn a handover into a removal.
"""

import sqlalchemy as sa
from alembic import op

revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "project_assignments",
        sa.Column(
            "handed_over_to",
            sa.Uuid(),
            sa.ForeignKey("users.id", name="fk_project_assignments_handed_over_to_users"),
            nullable=True,
        ),
    )
    op.create_check_constraint(
        "ck_project_assignments_handover_is_ended",
        "project_assignments",
        "handed_over_to IS NULL OR removed_at IS NOT NULL",
    )


def downgrade() -> None:
    op.drop_constraint("ck_project_assignments_handover_is_ended", "project_assignments", type_="check")
    op.drop_constraint("fk_project_assignments_handed_over_to_users", "project_assignments", type_="foreignkey")
    op.drop_column("project_assignments", "handed_over_to")

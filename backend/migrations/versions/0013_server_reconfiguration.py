"""What the engineer answers on a step, and where a step sits on the path through a reconfiguration checklist

Revision ID: 0013
Revises: 0012

`answers` is what the engineer entered on the step (yes/no, numbers, text, checkboxes), checked by the server and fixed
once the step is complete. `step_key` and `path_group` are copied from the SOP step when the checklist is generated;
only the server reconfiguration set has them. `applies` and `blocked_reason` are worked out again by the server on
every answer and every change of a step's state: a step that does not apply is hidden and not counted, a blocked one is
shown with its reason and cannot be written on. Existing rows get no answers, no key and no group, apply, and are
not blocked, so every existing checklist behaves as before. Downgrading drops the columns.
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0013"
down_revision = "0012"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "checklist_steps",
        sa.Column("answers", postgresql.JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")),
    )
    op.add_column("checklist_steps", sa.Column("step_key", sa.String(40), nullable=True))
    op.add_column("checklist_steps", sa.Column("path_group", sa.String(40), nullable=True))
    op.add_column("checklist_steps", sa.Column("applies", sa.Boolean(), nullable=False, server_default=sa.true()))
    op.add_column("checklist_steps", sa.Column("blocked_reason", sa.Text(), nullable=True))


def downgrade() -> None:
    op.drop_column("checklist_steps", "blocked_reason")
    op.drop_column("checklist_steps", "applies")
    op.drop_column("checklist_steps", "path_group")
    op.drop_column("checklist_steps", "step_key")
    op.drop_column("checklist_steps", "answers")

"""The order in which project records were saved

Revision ID: 0014
Revises: 0013

The modules of one confirmation all carry the same `createdAt`, and records were read with no order, so the screens
showed modules in whatever order the database happened to hold the rows, which an update could change. `seq` numbers
each record when it is added and never changes afterwards. Existing rows are numbered in the order they are held now,
which is the order the Admin's screens have been showing. Downgrading drops the column.
"""

import sqlalchemy as sa
from alembic import op

revision = "0014"
down_revision = "0013"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("project_records", sa.Column("seq", sa.BigInteger(), sa.Identity(), nullable=False))


def downgrade() -> None:
    op.drop_column("project_records", "seq")

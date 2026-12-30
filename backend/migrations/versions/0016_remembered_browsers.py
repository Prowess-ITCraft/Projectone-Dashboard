"""Browsers that have signed in before, and which of them a sign-in attempt came from

Revision ID: 0016
Revises: 0015

A remembered browser has its own limit on wrong passwords, so other people's attempts on the same email do not keep it
out. Only the SHA-256 of its cookie is stored. Existing browsers are remembered from their next sign-in. Downgrading
forgets them all; the limits then count every attempt by email again.
"""

import sqlalchemy as sa
from alembic import op

revision = "0016"
down_revision = "0015"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "remembered_browsers",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("token_hash", sa.String(64), nullable=False),
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("token_hash", "user_id", name="uq_remembered_browsers_token_user"),
    )
    op.create_index("ix_remembered_browsers_user_id", "remembered_browsers", ["user_id"])
    op.add_column("login_attempts", sa.Column("browser_id", sa.Uuid(), nullable=True))


def downgrade() -> None:
    op.drop_column("login_attempts", "browser_id")
    op.drop_table("remembered_browsers")

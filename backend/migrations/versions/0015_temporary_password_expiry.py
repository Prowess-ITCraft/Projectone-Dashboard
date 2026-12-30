"""Temporary passwords that expire, in place of the shared default engineer password

Revision ID: 0015
Revises: 0014

Owner decision, 28 Dec 2026: an account that still holds the shared default password stops working at once, because
everyone who was given that password knows it, and its sessions end. An Admin resets it to a password of its own. Any
other account still waiting for its first password change gets 48 hours from now.

Downgrading drops the expiry; no account is marked as holding the default, because none does.
"""

import sqlalchemy as sa
from alembic import op

revision = "0015"
down_revision = "0014"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("users", sa.Column("temporary_password_expires_at", sa.DateTime(timezone=True), nullable=True))
    op.execute("DELETE FROM sessions WHERE user_id IN (SELECT id FROM users WHERE password_is_default)")
    op.execute(
        "UPDATE users SET must_change_password = true, temporary_password_expires_at = "
        "CASE WHEN password_is_default THEN now() ELSE now() + interval '48 hours' END "
        "WHERE password_hash IS NOT NULL AND (must_change_password OR password_is_default)"
    )
    op.drop_column("users", "password_is_default")


def downgrade() -> None:
    op.add_column("users", sa.Column("password_is_default", sa.Boolean(), server_default="false", nullable=False))
    op.drop_column("users", "temporary_password_expires_at")

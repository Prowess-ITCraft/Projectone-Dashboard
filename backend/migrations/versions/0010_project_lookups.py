"""The customer lookup sheets of a project, and the manage_lookup action

Revision ID: 0010
Revises: 0009

`project_lookups` keeps every uploaded version; the highest one is the current table. Nothing is added to
`checklist_steps`: which step shows which view is read from the SOP when the checklist is read. Admin gains
`manage_lookup` (roles are data in role_actions). Downgrading drops the lookups; the uploaded files stay in
`stored_files`.
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0010"
down_revision = "0009"
branch_labels = None
depends_on = None

ADMIN_ADDED = ("manage_lookup",)


def upgrade() -> None:
    op.create_table(
        "project_lookups",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("kind", sa.String(40), nullable=False, server_default="domain"),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("file_id", sa.Uuid(), nullable=False),
        sa.Column("parsed", postgresql.JSONB(), nullable=False),
        sa.Column("warnings", postgresql.JSONB(), nullable=False),
        sa.Column("uploaded_by", sa.Uuid(), nullable=False),
        sa.Column("uploaded_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.PrimaryKeyConstraint("id", name="pk_project_lookups"),
        sa.ForeignKeyConstraint(
            ["project_id"], ["projects.id"], name="fk_project_lookups_project_id_projects", ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(["file_id"], ["stored_files.id"], name="fk_project_lookups_file_id_stored_files"),
        sa.ForeignKeyConstraint(["uploaded_by"], ["users.id"], name="fk_project_lookups_uploaded_by_users"),
    )
    op.create_index(
        "uq_project_lookups_project_id_kind_version",
        "project_lookups",
        ["project_id", "kind", "version"],
        unique=True,
    )
    actions = sa.table("role_actions", sa.column("role_key", sa.String), sa.column("action", sa.String))
    op.bulk_insert(actions, [{"role_key": "admin", "action": a} for a in ADMIN_ADDED])


def downgrade() -> None:
    op.execute("DELETE FROM role_actions WHERE action = 'manage_lookup'")
    op.drop_table("project_lookups")

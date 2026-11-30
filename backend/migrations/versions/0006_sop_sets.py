"""SOP step sets, and the SOP link and evidence flags on a project's checklist steps

Revision ID: 0006
Revises: 0005

See ADR 0007. The tables start empty: the first set is data, loaded by scripts/seed_sop.py.
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None

NOW = sa.text("now()")


def upgrade() -> None:
    op.create_table(
        "sop_sets",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("key", sa.String(80), nullable=False, unique=True),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("module_type", sa.String(80), nullable=True),
        sa.Column("work_type", sa.String(20), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=NOW),
        sa.CheckConstraint("work_type IN ('new', 'existing')", name="ck_sop_sets_known_work_type"),
    )
    op.create_index("ix_sop_sets_module_type_work_type", "sop_sets", ["module_type", "work_type"])
    op.create_table(
        "sop_versions",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("sop_set_id", sa.Uuid(), sa.ForeignKey("sop_sets.id", ondelete="CASCADE"), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(20), nullable=False, server_default="draft"),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("published_by", sa.Uuid(), sa.ForeignKey("users.id"), nullable=True),
        sa.CheckConstraint("status IN ('draft', 'published')", name="ck_sop_versions_known_status"),
    )
    op.create_index("uq_sop_versions_set_version", "sop_versions", ["sop_set_id", "version"], unique=True)
    op.create_table(
        "sop_steps",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("version_id", sa.Uuid(), sa.ForeignKey("sop_versions.id", ondelete="CASCADE"), nullable=False),
        sa.Column("phase", sa.String(20), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("title", sa.String(300), nullable=False),
        sa.Column("instructions", sa.Text(), nullable=False, server_default=""),
        sa.Column("evidence_required", sa.Boolean(), nullable=False, server_default="true"),
        sa.Column("evidence_hint", sa.Text(), nullable=False, server_default=""),
        sa.Column("params", postgresql.JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.CheckConstraint("phase IN ('installation', 'configuration')", name="ck_sop_steps_known_phase"),
    )
    op.create_index("ix_sop_steps_version_id", "sop_steps", ["version_id", "phase", "position"])

    op.add_column(
        "checklist_steps",
        sa.Column(
            "sop_version_id",
            sa.Uuid(),
            sa.ForeignKey("sop_versions.id", name="fk_checklist_steps_sop_version_id", ondelete="SET NULL"),
        ),
    )
    op.add_column(
        "checklist_steps",
        sa.Column(
            "sop_step_id",
            sa.Uuid(),
            sa.ForeignKey("sop_steps.id", name="fk_checklist_steps_sop_step_id", ondelete="SET NULL"),
        ),
    )
    op.add_column(
        "checklist_steps", sa.Column("evidence_required", sa.Boolean(), nullable=False, server_default="true")
    )
    op.add_column("checklist_steps", sa.Column("evidence_hint", sa.Text(), nullable=False, server_default=""))

    op.bulk_insert(
        sa.table("role_actions", sa.column("role_key", sa.String), sa.column("action", sa.String)),
        [{"role_key": "admin", "action": "manage_sop"}],
    )


def downgrade() -> None:
    op.execute("DELETE FROM role_actions WHERE action = 'manage_sop'")
    op.drop_column("checklist_steps", "evidence_hint")
    op.drop_column("checklist_steps", "evidence_required")
    op.drop_column("checklist_steps", "sop_step_id")
    op.drop_column("checklist_steps", "sop_version_id")
    op.drop_table("sop_steps")
    op.drop_table("sop_versions")
    op.drop_table("sop_sets")

"""One checklist per module, with a draft and a published status; steps belong to a checklist

Revision ID: 0007
Revises: 0006

See ADR 0008. Every project that already has steps gets one published, whole-project checklist holding them, so
nothing disappears from an engineer's screen.
"""

import sqlalchemy as sa
from alembic import op

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None

NOW = sa.text("now()")


def upgrade() -> None:
    op.create_table(
        "project_checklists",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("project_id", sa.Uuid(), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("module_ref", sa.String(80), nullable=True),
        sa.Column("module_type", sa.String(80), nullable=True),
        sa.Column("work_type", sa.String(20), nullable=False),
        sa.Column("status", sa.String(20), nullable=False, server_default="draft"),
        sa.Column("sop_version_id", sa.Uuid(), sa.ForeignKey("sop_versions.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_by", sa.Uuid(), sa.ForeignKey("users.id"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=NOW),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("published_by", sa.Uuid(), sa.ForeignKey("users.id"), nullable=True),
        sa.CheckConstraint("work_type IN ('new', 'existing')", name="ck_project_checklists_known_work_type"),
        sa.CheckConstraint("status IN ('draft', 'published')", name="ck_project_checklists_known_status"),
    )
    # NULL is never equal to NULL in a unique index, so the whole-project checklist has an index of its own
    op.create_index(
        "uq_project_checklists_module",
        "project_checklists",
        ["project_id", "module_ref"],
        unique=True,
        postgresql_where=sa.text("module_ref IS NOT NULL"),
    )
    op.create_index(
        "uq_project_checklists_whole_project",
        "project_checklists",
        ["project_id"],
        unique=True,
        postgresql_where=sa.text("module_ref IS NULL"),
    )

    op.add_column(
        "checklist_steps",
        sa.Column(
            "checklist_id",
            sa.Uuid(),
            sa.ForeignKey("project_checklists.id", name="fk_checklist_steps_checklist_id", ondelete="CASCADE"),
            nullable=True,
        ),
    )
    # existing steps: one published, whole-project checklist per project that has any
    op.execute(
        """
        INSERT INTO project_checklists (id, project_id, work_type, status, sop_version_id, created_at, published_at)
        SELECT gen_random_uuid(), s.project_id, 'new', 'published',
               (SELECT x.sop_version_id FROM checklist_steps x
                 WHERE x.project_id = s.project_id AND x.sop_version_id IS NOT NULL
                 ORDER BY x.created_at LIMIT 1),
               min(s.created_at), now()
          FROM checklist_steps s
         GROUP BY s.project_id
        """
    )
    op.execute(
        """
        UPDATE checklist_steps AS s SET checklist_id = c.id
          FROM project_checklists c
         WHERE c.project_id = s.project_id AND c.module_ref IS NULL
        """
    )
    op.alter_column("checklist_steps", "checklist_id", nullable=False)
    op.create_index("ix_checklist_steps_checklist_id", "checklist_steps", ["checklist_id", "phase", "position"])


def downgrade() -> None:
    # a draft was never visible to an engineer and has no place in the old one-checklist layout: its steps go with it
    op.execute(
        "DELETE FROM checklist_steps WHERE checklist_id IN (SELECT id FROM project_checklists WHERE status = 'draft')"
    )
    op.drop_index("ix_checklist_steps_checklist_id", table_name="checklist_steps")
    op.drop_column("checklist_steps", "checklist_id")
    op.drop_index("uq_project_checklists_whole_project", table_name="project_checklists")
    op.drop_index("uq_project_checklists_module", table_name="project_checklists")
    op.drop_table("project_checklists")

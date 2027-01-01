"""Add templates and guidelines tables."""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision: str = "d4e5f6a7b8c0"
down_revision: str | Sequence[str] | None = "c3d4e5f6a7b9"


def upgrade() -> None:
    """Create templates and guidelines tables."""
    op.create_table(
        "templates",
        sa.Column("id", sa.Text, primary_key=True),
        sa.Column("organization_id", sa.Text, nullable=False),
        sa.Column("project_id", sa.Text, nullable=False),
        sa.Column("name", sa.Text, nullable=False),
        sa.Column("kind", sa.Text, nullable=False),
        sa.Column("text", sa.Text, nullable=False),
        sa.Column("must_have", JSONB, nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column("used", sa.Integer, nullable=False, server_default=sa.text("0")),
        sa.Column("lives_in", sa.Text, nullable=False, server_default=sa.text("'here'")),
        sa.Column("created_by", sa.Text, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["organization_id", "project_id"],
            ["projects.organization_id", "projects.id"],
            name="templates_organization_id_project_id_fkey",
        ),
    )
    op.create_index("templates_by_project", "templates", ["organization_id", "project_id"])
    op.create_table(
        "template_seeds",
        sa.Column("organization_id", sa.Text, primary_key=True),
        sa.Column("project_id", sa.Text, primary_key=True),
        sa.ForeignKeyConstraint(
            ["organization_id", "project_id"],
            ["projects.organization_id", "projects.id"],
            name="template_seeds_organization_id_project_id_fkey",
        ),
    )
    op.create_table(
        "guidelines",
        sa.Column("id", sa.Text, primary_key=True),
        sa.Column("organization_id", sa.Text, nullable=False),
        sa.Column("project_id", sa.Text, nullable=False),
        sa.Column("name", sa.Text, nullable=False),
        sa.Column("text", sa.Text, nullable=False),
        sa.Column("given_when", sa.Text, nullable=False, server_default=sa.text("'always'")),
        sa.Column("created_by", sa.Text, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["organization_id", "project_id"],
            ["projects.organization_id", "projects.id"],
            name="guidelines_organization_id_project_id_fkey",
        ),
    )
    op.create_index("guidelines_by_project", "guidelines", ["organization_id", "project_id"])

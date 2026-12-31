"""add projects."""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "50f5bac89f53"
down_revision: str | Sequence[str] | None = None


def upgrade() -> None:
    """Add projects with milestones."""
    op.create_table(
        "projects",
        sa.Column("id", sa.Text, primary_key=True),
        sa.Column("organization_id", sa.Text, nullable=False),
        sa.Column("name", sa.Text, nullable=False),
        sa.Column("short_name", sa.Text, nullable=False),
        sa.Column("goal", sa.Text, nullable=False),
        sa.Column("kind", sa.Text, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_by", sa.Text, nullable=False),
        sa.UniqueConstraint("organization_id", "short_name"),
        # Lets other tables prove that their project is in the same organization.
        sa.UniqueConstraint("organization_id", "id"),
        sa.CheckConstraint("kind IN ('engineering', 'research', 'both')", "projects_kind"),
    )
    op.create_table(
        "milestones",
        sa.Column("id", sa.Text, primary_key=True),
        sa.Column("organization_id", sa.Text, nullable=False),
        sa.Column("project_id", sa.Text, nullable=False),
        sa.Column("name", sa.Text, nullable=False),
        sa.Column("due_on", sa.Date),
        sa.Column("done_at", sa.DateTime(timezone=True)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["organization_id", "project_id"], ["projects.organization_id", "projects.id"]
        ),
    )
    op.create_index("milestones_by_project", "milestones", ["organization_id", "project_id"])

"""add epics."""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "dd57bb3d62d6"
down_revision: str | Sequence[str] | None = "d98726011222"


def upgrade() -> None:
    """Add uses_epics on projects, the epics table, and epic_id on tickets."""
    op.add_column(
        "projects",
        sa.Column("uses_epics", sa.Boolean, nullable=False, server_default=sa.text("true")),
    )

    op.create_table(
        "epics",
        sa.Column("id", sa.Text, primary_key=True),
        *_project_columns(),
        sa.Column("number", sa.Integer, nullable=False),
        sa.Column("title", sa.Text, nullable=False),
        sa.Column("goal", sa.Text, nullable=False),
        sa.Column("done_when", sa.Text, nullable=False),
        sa.Column("stop_when", sa.Text, nullable=False),
        sa.Column("stopped", sa.Boolean, nullable=False, server_default=sa.text("false")),
        sa.Column("stopped_reason", sa.Text),
        sa.Column("version", sa.Integer, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_by", sa.Text, nullable=False),
        sa.UniqueConstraint("project_id", "number"),
        sa.UniqueConstraint("project_id", "id"),
    )
    op.create_index("epics_by_project", "epics", ["organization_id", "project_id", "number"])

    op.add_column("tickets", sa.Column("epic_id", sa.Text))
    op.create_foreign_key(
        "tickets_epic_same_project",
        "tickets",
        "epics",
        ["project_id", "epic_id"],
        ["project_id", "id"],
        ondelete="SET NULL",
    )


def _project_columns() -> tuple[sa.schema.SchemaItem, ...]:
    """The organization and project of a record. The project must be in the organization."""
    return (
        sa.Column("organization_id", sa.Text, nullable=False),
        sa.Column("project_id", sa.Text, nullable=False),
        sa.ForeignKeyConstraint(
            ["organization_id", "project_id"], ["projects.organization_id", "projects.id"]
        ),
    )

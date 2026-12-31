"""add links."""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "c8ab97704c13"
down_revision: str | Sequence[str] | None = "67a19cbe58d2"

_KINDS = (
    "'question', 'hypothesis', 'decision', 'paper', 'experiment', 'run', "
    "'claim', 'ticket', 'epic', 'artifact', 'section', 'idea', 'course'"
)


def upgrade() -> None:
    """Add the shared links table connecting records in one project."""
    op.create_table(
        "links",
        sa.Column("id", sa.Text, primary_key=True),
        sa.Column("organization_id", sa.Text, nullable=False),
        sa.Column("project_id", sa.Text, nullable=False),
        sa.Column("from_kind", sa.Text, nullable=False),
        sa.Column("from_id", sa.Text, nullable=False),
        sa.Column("to_kind", sa.Text, nullable=False),
        sa.Column("to_id", sa.Text, nullable=False),
        sa.Column("meaning", sa.Text, nullable=False),
        sa.Column("created_by", sa.Text, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["organization_id", "project_id"], ["projects.organization_id", "projects.id"]
        ),
        sa.UniqueConstraint(
            "project_id",
            "from_kind",
            "from_id",
            "to_kind",
            "to_id",
            name="links_unique_pair",
        ),
        sa.CheckConstraint(f"from_kind IN ({_KINDS})", "links_from_kind"),
        sa.CheckConstraint(f"to_kind IN ({_KINDS})", "links_to_kind"),
    )
    op.create_index(
        "links_by_from",
        "links",
        ["organization_id", "from_kind", "from_id"],
    )
    op.create_index(
        "links_by_to",
        "links",
        ["organization_id", "to_kind", "to_id"],
    )
    op.create_index(
        "links_by_project",
        "links",
        ["organization_id", "project_id"],
    )

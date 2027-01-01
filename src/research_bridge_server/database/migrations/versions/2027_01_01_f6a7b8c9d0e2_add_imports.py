"""Add import_previews and imported_items tables."""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision: str = "f6a7b8c9d0e2"
down_revision: str | Sequence[str] | None = "e5f6a7b8c9d1"


def upgrade() -> None:
    """Create import_previews and imported_items tables."""
    op.create_table(
        "import_previews",
        sa.Column("id", sa.Text, primary_key=True),
        sa.Column("organization_id", sa.Text, nullable=False),
        sa.Column("project_id", sa.Text, nullable=False),
        sa.Column("source", sa.Text, nullable=False),
        sa.Column("milestone_mode", sa.Text, nullable=False, server_default=sa.text("'none'")),
        sa.Column("preview", JSONB, nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("snapshot_ticket_count", sa.Integer, nullable=False, server_default=sa.text("0")),
        sa.Column("status", sa.Text, nullable=False, server_default=sa.text("'pending'")),
        sa.Column("created_by", sa.Text, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["organization_id", "project_id"],
            ["projects.organization_id", "projects.id"],
            name="import_previews_organization_id_project_id_fkey",
        ),
    )
    op.create_index(
        "import_previews_by_project", "import_previews", ["organization_id", "project_id"]
    )
    op.create_table(
        "imported_items",
        sa.Column("id", sa.Text, primary_key=True),
        sa.Column("organization_id", sa.Text, nullable=False),
        sa.Column("project_id", sa.Text, nullable=False),
        sa.Column("source_key", sa.Text, nullable=False),
        sa.Column("ticket_id", sa.Text, nullable=False),
        sa.Column("source_hash", sa.Text, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["organization_id", "project_id"],
            ["projects.organization_id", "projects.id"],
            name="imported_items_organization_id_project_id_fkey",
        ),
        sa.UniqueConstraint("project_id", "source_key", name="imported_items_project_source_key"),
    )
    op.create_index(
        "imported_items_by_project", "imported_items", ["organization_id", "project_id"]
    )

"""Add repositories and pull requests tables."""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision: str = "b2c3d4e5f6a8"
down_revision: str | Sequence[str] | None = "a1b2c3d4e5f7"


def upgrade() -> None:
    """Create repositories and pull_requests tables."""
    op.create_table(
        "repositories",
        sa.Column("id", sa.Text, primary_key=True),
        sa.Column("organization_id", sa.Text, nullable=False),
        sa.Column("project_id", sa.Text, nullable=False),
        sa.Column("address", sa.Text, nullable=False),
        sa.Column("owner", sa.Text, nullable=False),
        sa.Column("name", sa.Text, nullable=False),
        sa.Column("access", sa.Text, nullable=False),
        sa.Column("encrypted_token", sa.Text),
        sa.Column(
            "required_permissions", JSONB, nullable=False, server_default=sa.text("'[]'::jsonb")
        ),
        sa.Column("created_by", sa.Text, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["organization_id", "project_id"],
            ["projects.organization_id", "projects.id"],
            name="repositories_organization_id_project_id_fkey",
        ),
        sa.UniqueConstraint(
            "project_id", "owner", "name", name="repositories_project_owner_name_key"
        ),
        sa.UniqueConstraint("organization_id", "id", name="repositories_organization_id_id_key"),
    )
    op.create_index("repositories_by_project", "repositories", ["organization_id", "project_id"])
    op.create_table(
        "pull_requests",
        sa.Column("id", sa.Text, primary_key=True),
        sa.Column("organization_id", sa.Text, nullable=False),
        sa.Column("project_id", sa.Text, nullable=False),
        sa.Column("repository_id", sa.Text, nullable=False),
        sa.Column("ticket_id", sa.Text, nullable=False),
        sa.Column("sprint_id", sa.Text),
        sa.Column("part_number", sa.Integer),
        sa.Column("number", sa.Integer, nullable=False),
        sa.Column("url", sa.Text, nullable=False),
        sa.Column("title", sa.Text, nullable=False),
        sa.Column("branch", sa.Text, nullable=False),
        sa.Column("state", sa.Text, nullable=False),
        sa.Column("checks_state", sa.Text, nullable=False),
        sa.Column("checks_detail", JSONB, nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column("head_sha", sa.Text),
        sa.Column("commits", JSONB, nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column("last_error", sa.Text),
        sa.Column("checked_at", sa.DateTime(timezone=True)),
        sa.Column("created_by", sa.Text, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["organization_id", "project_id"],
            ["projects.organization_id", "projects.id"],
            name="pull_requests_organization_id_project_id_fkey",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "repository_id"],
            ["repositories.organization_id", "repositories.id"],
            name="pull_requests_repository_fkey",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["project_id", "ticket_id"],
            ["tickets.project_id", "tickets.id"],
            name="pull_requests_ticket_fkey",
        ),
    )
    op.create_index("pull_requests_by_ticket", "pull_requests", ["organization_id", "ticket_id"])
    op.create_index("pull_requests_by_repo", "pull_requests", ["organization_id", "repository_id"])

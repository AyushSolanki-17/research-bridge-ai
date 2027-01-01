"""Add usage_reports table."""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "e5f6a7b8c9d1"
down_revision: str | Sequence[str] | None = "d4e5f6a7b8c0"


def upgrade() -> None:
    """Create usage_reports table."""
    op.create_table(
        "usage_reports",
        sa.Column("id", sa.Text, primary_key=True),
        sa.Column("organization_id", sa.Text, nullable=False),
        sa.Column("project_id", sa.Text, nullable=False),
        sa.Column("ticket_id", sa.Text, nullable=False),
        sa.Column("agent_name", sa.Text, nullable=False),
        sa.Column("agent_model", sa.Text, nullable=False),
        sa.Column("billing_kind", sa.Text, nullable=False),
        sa.Column("minutes", sa.Double),
        sa.Column("tokens_in", sa.Integer),
        sa.Column("tokens_out", sa.Integer),
        sa.Column("cost_amount", sa.Double),
        sa.Column("cost_currency", sa.Text),
        sa.Column("reported_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["organization_id", "project_id"],
            ["projects.organization_id", "projects.id"],
            name="usage_reports_organization_id_project_id_fkey",
        ),
        sa.ForeignKeyConstraint(
            ["project_id", "ticket_id"],
            ["tickets.project_id", "tickets.id"],
            name="usage_reports_ticket_fkey",
        ),
    )
    op.create_index("usage_reports_by_ticket", "usage_reports", ["organization_id", "ticket_id"])
    op.create_index(
        "usage_reports_by_project",
        "usage_reports",
        ["organization_id", "project_id", "reported_at"],
    )

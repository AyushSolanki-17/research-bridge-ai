"""add agent work record and activity."""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision: str = "b2c3d4e5f6a7"
down_revision: str | Sequence[str] | None = "a1b2c3d4e5f6"


def upgrade() -> None:
    """Add structured work-report columns to agent_attempts and an agent_activity table."""
    op.add_column(
        "agent_attempts",
        sa.Column("commits", JSONB, nullable=False, server_default=sa.text("'[]'::jsonb")),
    )
    op.add_column(
        "agent_attempts",
        sa.Column("checks", JSONB, nullable=False, server_default=sa.text("'[]'::jsonb")),
    )
    op.add_column(
        "agent_attempts",
        sa.Column("no_checks_reason", sa.Text, nullable=False, server_default=""),
    )
    op.add_column(
        "agent_attempts",
        sa.Column("problems", sa.Text, nullable=False, server_default=""),
    )
    op.add_column(
        "agent_attempts",
        sa.Column("not_done", JSONB, nullable=False, server_default=sa.text("'[]'::jsonb")),
    )
    op.add_column(
        "agent_attempts",
        sa.Column("runs", JSONB, nullable=False, server_default=sa.text("'[]'::jsonb")),
    )
    op.add_column(
        "agent_attempts",
        sa.Column("artifacts", JSONB, nullable=False, server_default=sa.text("'[]'::jsonb")),
    )
    op.add_column(
        "agent_attempts",
        sa.Column("pull_requests", JSONB, nullable=False, server_default=sa.text("'[]'::jsonb")),
    )
    op.add_column(
        "agent_attempts",
        sa.Column("source", sa.Text, nullable=False, server_default="reported by the agent"),
    )

    op.create_table(
        "agent_activity",
        sa.Column("id", sa.Text, primary_key=True),
        sa.Column("organization_id", sa.Text, nullable=False),
        sa.Column("project_id", sa.Text, nullable=False),
        sa.Column(
            "task_id",
            sa.Text,
            sa.ForeignKey("agent_tasks.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "attempt_id",
            sa.Text,
            sa.ForeignKey("agent_attempts.id", ondelete="SET NULL"),
        ),
        sa.Column("kind", sa.Text, nullable=False),
        sa.Column("agent_name", sa.Text, nullable=False, server_default=""),
        sa.Column("agent_model", sa.Text, nullable=False, server_default=""),
        sa.Column("text", sa.Text, nullable=False),
        sa.Column("at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["organization_id", "project_id"], ["projects.organization_id", "projects.id"]
        ),
    )
    op.create_index(
        "agent_activity_by_project", "agent_activity", ["organization_id", "project_id", "at"]
    )

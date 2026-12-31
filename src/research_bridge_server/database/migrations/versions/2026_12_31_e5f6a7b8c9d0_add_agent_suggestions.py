"""add agent suggestions."""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision: str = "e5f6a7b8c9d0"
down_revision: str | Sequence[str] | None = "d4e5f6a7b8c9"


def upgrade() -> None:
    """Add agent_suggestions table for research items proposed by agents."""
    op.create_table(
        "agent_suggestions",
        sa.Column("id", sa.Text, primary_key=True),
        sa.Column("organization_id", sa.Text, nullable=False),
        sa.Column("project_id", sa.Text, nullable=False),
        sa.Column(
            "task_id",
            sa.Text,
            sa.ForeignKey("agent_tasks.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("kind", sa.Text, nullable=False),
        sa.Column("text", sa.Text, nullable=False),
        sa.Column("reason", sa.Text, nullable=False, server_default=""),
        sa.Column("sources", JSONB, nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column("agent_name", sa.Text, nullable=False, server_default=""),
        sa.Column("agent_model", sa.Text, nullable=False, server_default=""),
        sa.Column("state", sa.Text, nullable=False, server_default="pending"),
        sa.Column("refusal_reason", sa.Text),
        sa.Column("created_record_id", sa.Text),
        sa.Column("decided_by", sa.Text),
        sa.Column("decided_at", sa.DateTime(timezone=True)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["organization_id", "project_id"], ["projects.organization_id", "projects.id"]
        ),
        sa.CheckConstraint(
            "kind IN ('question', 'decision', 'paper', 'claim')",
            "agent_suggestions_kind",
        ),
        sa.CheckConstraint(
            "state IN ('pending', 'accepted', 'refused')",
            "agent_suggestions_state",
        ),
    )
    op.create_index(
        "agent_suggestions_by_project",
        "agent_suggestions",
        ["organization_id", "project_id", "state", "created_at"],
    )

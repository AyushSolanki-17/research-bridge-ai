"""add agent queue."""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision: str = "a1b2c3d4e5f6"
down_revision: str | Sequence[str] | None = "4d474dce7e65"


def upgrade() -> None:
    """Add tables for agent connections, queued tasks, attempts, and questions."""
    op.create_table(
        "agent_connections",
        sa.Column("id", sa.Text, primary_key=True),
        sa.Column("organization_id", sa.Text, nullable=False),
        sa.Column("name", sa.Text, nullable=False),
        sa.Column("token_hash", sa.Text, nullable=False),
        sa.Column("project_ids", JSONB, nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True)),
        sa.Column("last_seen_at", sa.DateTime(timezone=True)),
        sa.Column("created_by", sa.Text, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("token_hash"),
    )
    op.create_index(
        "agent_connections_by_org", "agent_connections", ["organization_id", "created_at"]
    )

    op.create_table(
        "agent_tasks",
        sa.Column("id", sa.Text, primary_key=True),
        *_project_columns(),
        sa.Column("ticket_id", sa.Text, nullable=False),
        sa.Column("state", sa.Text, nullable=False),
        sa.Column("repository", sa.Text, nullable=False, server_default=""),
        sa.Column("branch", sa.Text, nullable=False, server_default=""),
        sa.Column("for_agent", sa.Text),
        sa.Column("attachments", JSONB, nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column("limits", JSONB, nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("agent_name", sa.Text),
        sa.Column("agent_model", sa.Text),
        sa.Column("agent_computer", sa.Text),
        sa.Column(
            "connection_id",
            sa.Text,
            sa.ForeignKey("agent_connections.id", ondelete="SET NULL"),
        ),
        sa.Column("last_word", sa.Text, nullable=False, server_default=""),
        sa.Column("last_seen_at", sa.DateTime(timezone=True)),
        sa.Column("version", sa.Integer, nullable=False, server_default="1"),
        sa.Column("created_by", sa.Text, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["project_id", "ticket_id"], ["tickets.project_id", "tickets.id"]),
        sa.CheckConstraint(
            "state IN ('queued', 'taken', 'asking', 'in_review', 'approved', 'sent_back', "
            "'no_news')",
            "agent_tasks_state",
        ),
    )
    op.create_index("agent_tasks_by_org", "agent_tasks", ["organization_id", "state", "created_at"])
    op.create_index(
        "agent_tasks_by_ticket", "agent_tasks", ["organization_id", "project_id", "ticket_id"]
    )

    op.create_table(
        "agent_attempts",
        sa.Column("id", sa.Text, primary_key=True),
        *_project_columns(),
        sa.Column(
            "task_id",
            sa.Text,
            sa.ForeignKey("agent_tasks.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "connection_id",
            sa.Text,
            sa.ForeignKey("agent_connections.id", ondelete="SET NULL"),
        ),
        sa.Column("agent_name", sa.Text, nullable=False),
        sa.Column("agent_model", sa.Text, nullable=False),
        sa.Column("agent_computer", sa.Text, nullable=False, server_default=""),
        sa.Column("branch", sa.Text, nullable=False, server_default=""),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ended_at", sa.DateTime(timezone=True)),
        sa.Column("summary", sa.Text, nullable=False, server_default=""),
        sa.Column("status", sa.Text, nullable=False, server_default="active"),
    )
    op.create_index("agent_attempts_by_task", "agent_attempts", ["task_id", "started_at"])

    op.create_table(
        "agent_questions",
        sa.Column("id", sa.Text, primary_key=True),
        *_project_columns(),
        sa.Column(
            "task_id",
            sa.Text,
            sa.ForeignKey("agent_tasks.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("question", sa.Text, nullable=False),
        sa.Column("answer", sa.Text),
        sa.Column("answered_by", sa.Text),
        sa.Column("answered_at", sa.DateTime(timezone=True)),
        sa.Column("seen_by_agent_at", sa.DateTime(timezone=True)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index(
        "agent_questions_open_by_org",
        "agent_questions",
        ["organization_id", "answered_at", "created_at"],
    )
    op.create_index("agent_questions_by_task", "agent_questions", ["task_id", "created_at"])


def _project_columns() -> tuple[sa.schema.SchemaItem, ...]:
    """The organization and project of a record. The project must be in the organization."""
    return (
        sa.Column("organization_id", sa.Text, nullable=False),
        sa.Column("project_id", sa.Text, nullable=False),
        sa.ForeignKeyConstraint(
            ["organization_id", "project_id"], ["projects.organization_id", "projects.id"]
        ),
    )

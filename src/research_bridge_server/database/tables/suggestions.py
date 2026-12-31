"""The tables of suggestions, as the newest migration leaves them."""

from sqlalchemy import Column, DateTime, ForeignKeyConstraint, Index, Table, Text, text
from sqlalchemy.dialects.postgresql import JSONB

from research_bridge_server.database.tables.metadata import metadata

agent_suggestions_table = Table(
    "agent_suggestions",
    metadata,
    Column("id", Text, primary_key=True),
    Column("organization_id", Text, nullable=False),
    Column("project_id", Text, nullable=False),
    Column("task_id", Text, nullable=False),
    Column("kind", Text, nullable=False),
    Column("text", Text, nullable=False),
    Column("reason", Text, nullable=False, server_default=text("''::text")),
    Column("sources", JSONB, nullable=False, server_default=text("'[]'::jsonb")),
    Column("agent_name", Text, nullable=False, server_default=text("''::text")),
    Column("agent_model", Text, nullable=False, server_default=text("''::text")),
    Column("state", Text, nullable=False, server_default=text("'pending'::text")),
    Column("refusal_reason", Text),
    Column("created_record_id", Text),
    Column("decided_by", Text),
    Column("decided_at", DateTime(timezone=True)),
    Column("created_at", DateTime(timezone=True), nullable=False),
    ForeignKeyConstraint(
        ["organization_id", "project_id"],
        ["projects.organization_id", "projects.id"],
        name="agent_suggestions_organization_id_project_id_fkey",
    ),
    ForeignKeyConstraint(
        ["task_id"], ["agent_tasks.id"], name="agent_suggestions_task_id_fkey", ondelete="CASCADE"
    ),
    Index("agent_suggestions_by_project", "organization_id", "project_id", "state", "created_at"),
)

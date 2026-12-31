"""The tables of agent tasks, as the newest migration leaves them."""

from sqlalchemy import Column, DateTime, ForeignKeyConstraint, Index, Integer, Table, Text, text
from sqlalchemy.dialects.postgresql import JSONB

from research_bridge_server.database.tables.metadata import metadata

agent_tasks_table = Table(
    "agent_tasks",
    metadata,
    Column("id", Text, primary_key=True),
    Column("organization_id", Text, nullable=False),
    Column("project_id", Text, nullable=False),
    Column("ticket_id", Text, nullable=False),
    Column("state", Text, nullable=False),
    Column("repository", Text, nullable=False, server_default=text("''::text")),
    Column("branch", Text, nullable=False, server_default=text("''::text")),
    Column("for_agent", Text),
    Column("attachments", JSONB, nullable=False, server_default=text("'[]'::jsonb")),
    Column("limits", JSONB, nullable=False, server_default=text("'{}'::jsonb")),
    Column("agent_name", Text),
    Column("agent_model", Text),
    Column("agent_computer", Text),
    Column("connection_id", Text),
    Column("last_word", Text, nullable=False, server_default=text("''::text")),
    Column("last_seen_at", DateTime(timezone=True)),
    Column("version", Integer, nullable=False, server_default=text("1")),
    Column("created_by", Text, nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("changed_files", JSONB, nullable=False, server_default=text("'[]'::jsonb")),
    Column("file_warnings", JSONB, nullable=False, server_default=text("'[]'::jsonb")),
    ForeignKeyConstraint(
        ["connection_id"],
        ["agent_connections.id"],
        name="agent_tasks_connection_id_fkey",
        ondelete="SET NULL",
    ),
    ForeignKeyConstraint(
        ["organization_id", "project_id"],
        ["projects.organization_id", "projects.id"],
        name="agent_tasks_organization_id_project_id_fkey",
    ),
    ForeignKeyConstraint(
        ["project_id", "ticket_id"],
        ["tickets.project_id", "tickets.id"],
        name="agent_tasks_project_id_ticket_id_fkey",
    ),
    Index("agent_tasks_by_org", "organization_id", "state", "created_at"),
    Index("agent_tasks_by_ticket", "organization_id", "project_id", "ticket_id"),
)

agent_attempts_table = Table(
    "agent_attempts",
    metadata,
    Column("id", Text, primary_key=True),
    Column("organization_id", Text, nullable=False),
    Column("project_id", Text, nullable=False),
    Column("task_id", Text, nullable=False),
    Column("connection_id", Text),
    Column("agent_name", Text, nullable=False),
    Column("agent_model", Text, nullable=False),
    Column("agent_computer", Text, nullable=False, server_default=text("''::text")),
    Column("branch", Text, nullable=False, server_default=text("''::text")),
    Column("started_at", DateTime(timezone=True), nullable=False),
    Column("ended_at", DateTime(timezone=True)),
    Column("summary", Text, nullable=False, server_default=text("''::text")),
    Column("status", Text, nullable=False, server_default=text("'active'::text")),
    Column("commits", JSONB, nullable=False, server_default=text("'[]'::jsonb")),
    Column("checks", JSONB, nullable=False, server_default=text("'[]'::jsonb")),
    Column("no_checks_reason", Text, nullable=False, server_default=text("''::text")),
    Column("problems", Text, nullable=False, server_default=text("''::text")),
    Column("not_done", JSONB, nullable=False, server_default=text("'[]'::jsonb")),
    Column("runs", JSONB, nullable=False, server_default=text("'[]'::jsonb")),
    Column("artifacts", JSONB, nullable=False, server_default=text("'[]'::jsonb")),
    Column("pull_requests", JSONB, nullable=False, server_default=text("'[]'::jsonb")),
    Column("source", Text, nullable=False, server_default=text("'reported by the agent'::text")),
    ForeignKeyConstraint(
        ["connection_id"],
        ["agent_connections.id"],
        name="agent_attempts_connection_id_fkey",
        ondelete="SET NULL",
    ),
    ForeignKeyConstraint(
        ["organization_id", "project_id"],
        ["projects.organization_id", "projects.id"],
        name="agent_attempts_organization_id_project_id_fkey",
    ),
    ForeignKeyConstraint(
        ["task_id"], ["agent_tasks.id"], name="agent_attempts_task_id_fkey", ondelete="CASCADE"
    ),
    Index("agent_attempts_by_task", "task_id", "started_at"),
)

agent_activity_table = Table(
    "agent_activity",
    metadata,
    Column("id", Text, primary_key=True),
    Column("organization_id", Text, nullable=False),
    Column("project_id", Text, nullable=False),
    Column("task_id", Text, nullable=False),
    Column("attempt_id", Text),
    Column("kind", Text, nullable=False),
    Column("agent_name", Text, nullable=False, server_default=text("''::text")),
    Column("agent_model", Text, nullable=False, server_default=text("''::text")),
    Column("text", Text, nullable=False),
    Column("at", DateTime(timezone=True), nullable=False),
    ForeignKeyConstraint(
        ["attempt_id"],
        ["agent_attempts.id"],
        name="agent_activity_attempt_id_fkey",
        ondelete="SET NULL",
    ),
    ForeignKeyConstraint(
        ["organization_id", "project_id"],
        ["projects.organization_id", "projects.id"],
        name="agent_activity_organization_id_project_id_fkey",
    ),
    ForeignKeyConstraint(
        ["task_id"], ["agent_tasks.id"], name="agent_activity_task_id_fkey", ondelete="CASCADE"
    ),
    Index("agent_activity_by_project", "organization_id", "project_id", "at"),
)

agent_questions_table = Table(
    "agent_questions",
    metadata,
    Column("id", Text, primary_key=True),
    Column("organization_id", Text, nullable=False),
    Column("project_id", Text, nullable=False),
    Column("task_id", Text, nullable=False),
    Column("question", Text, nullable=False),
    Column("answer", Text),
    Column("answered_by", Text),
    Column("answered_at", DateTime(timezone=True)),
    Column("seen_by_agent_at", DateTime(timezone=True)),
    Column("created_at", DateTime(timezone=True), nullable=False),
    ForeignKeyConstraint(
        ["organization_id", "project_id"],
        ["projects.organization_id", "projects.id"],
        name="agent_questions_organization_id_project_id_fkey",
    ),
    ForeignKeyConstraint(
        ["task_id"], ["agent_tasks.id"], name="agent_questions_task_id_fkey", ondelete="CASCADE"
    ),
    Index("agent_questions_by_task", "task_id", "created_at"),
    Index("agent_questions_open_by_org", "organization_id", "answered_at", "created_at"),
)

"""The tables of GitHub repositories and pull requests."""

from sqlalchemy import (
    Column,
    DateTime,
    ForeignKeyConstraint,
    Index,
    Integer,
    Table,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB

from research_bridge_server.database.tables.metadata import metadata

repositories_table = Table(
    "repositories",
    metadata,
    Column("id", Text, primary_key=True),
    Column("organization_id", Text, nullable=False),
    Column("project_id", Text, nullable=False),
    Column("address", Text, nullable=False),
    Column("owner", Text, nullable=False),
    Column("name", Text, nullable=False),
    Column("access", Text, nullable=False),
    Column("encrypted_token", Text),
    Column("required_permissions", JSONB, nullable=False, server_default=text("'[]'::jsonb")),
    Column("created_by", Text, nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
    ForeignKeyConstraint(
        ["organization_id", "project_id"],
        ["projects.organization_id", "projects.id"],
        name="repositories_organization_id_project_id_fkey",
    ),
    UniqueConstraint("project_id", "owner", "name", name="repositories_project_owner_name_key"),
    UniqueConstraint("organization_id", "id", name="repositories_organization_id_id_key"),
    Index("repositories_by_project", "organization_id", "project_id"),
)

pull_requests_table = Table(
    "pull_requests",
    metadata,
    Column("id", Text, primary_key=True),
    Column("organization_id", Text, nullable=False),
    Column("project_id", Text, nullable=False),
    Column("repository_id", Text, nullable=False),
    Column("ticket_id", Text, nullable=False),
    Column("sprint_id", Text),
    Column("part_number", Integer),
    Column("number", Integer, nullable=False),
    Column("url", Text, nullable=False),
    Column("title", Text, nullable=False),
    Column("branch", Text, nullable=False),
    Column("state", Text, nullable=False),
    Column("checks_state", Text, nullable=False),
    Column("checks_detail", JSONB, nullable=False, server_default=text("'[]'::jsonb")),
    Column("head_sha", Text),
    Column("commits", JSONB, nullable=False, server_default=text("'[]'::jsonb")),
    Column("last_error", Text),
    Column("checked_at", DateTime(timezone=True)),
    Column("created_by", Text, nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
    ForeignKeyConstraint(
        ["organization_id", "project_id"],
        ["projects.organization_id", "projects.id"],
        name="pull_requests_organization_id_project_id_fkey",
    ),
    ForeignKeyConstraint(
        ["organization_id", "repository_id"],
        ["repositories.organization_id", "repositories.id"],
        name="pull_requests_repository_fkey",
        ondelete="CASCADE",
    ),
    ForeignKeyConstraint(
        ["project_id", "ticket_id"],
        ["tickets.project_id", "tickets.id"],
        name="pull_requests_ticket_fkey",
    ),
    Index("pull_requests_by_ticket", "organization_id", "ticket_id"),
    Index("pull_requests_by_repo", "organization_id", "repository_id"),
)

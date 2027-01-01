"""The tables of templates and guidelines."""

from sqlalchemy import (
    Column,
    DateTime,
    ForeignKeyConstraint,
    Index,
    Integer,
    Table,
    Text,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB

from research_bridge_server.database.tables.metadata import metadata

templates_table = Table(
    "templates",
    metadata,
    Column("id", Text, primary_key=True),
    Column("organization_id", Text, nullable=False),
    Column("project_id", Text, nullable=False),
    Column("name", Text, nullable=False),
    Column("kind", Text, nullable=False),
    Column("text", Text, nullable=False),
    Column("must_have", JSONB, nullable=False, server_default=text("'[]'::jsonb")),
    Column("used", Integer, nullable=False, server_default=text("0")),
    Column("lives_in", Text, nullable=False, server_default=text("'here'")),
    Column("created_by", Text, nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
    ForeignKeyConstraint(
        ["organization_id", "project_id"],
        ["projects.organization_id", "projects.id"],
        name="templates_organization_id_project_id_fkey",
    ),
    Index("templates_by_project", "organization_id", "project_id"),
)

template_seeds_table = Table(
    "template_seeds",
    metadata,
    Column("organization_id", Text, primary_key=True),
    Column("project_id", Text, primary_key=True),
    ForeignKeyConstraint(
        ["organization_id", "project_id"],
        ["projects.organization_id", "projects.id"],
        name="template_seeds_organization_id_project_id_fkey",
    ),
)

guidelines_table = Table(
    "guidelines",
    metadata,
    Column("id", Text, primary_key=True),
    Column("organization_id", Text, nullable=False),
    Column("project_id", Text, nullable=False),
    Column("name", Text, nullable=False),
    Column("text", Text, nullable=False),
    Column("given_when", Text, nullable=False, server_default=text("'always'")),
    Column("created_by", Text, nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
    ForeignKeyConstraint(
        ["organization_id", "project_id"],
        ["projects.organization_id", "projects.id"],
        name="guidelines_organization_id_project_id_fkey",
    ),
    Index("guidelines_by_project", "organization_id", "project_id"),
)

"""The tables of projects, as the newest migration leaves them."""

from sqlalchemy import (
    Boolean,
    Column,
    Date,
    DateTime,
    ForeignKeyConstraint,
    Index,
    Table,
    Text,
    UniqueConstraint,
    text,
)

from research_bridge_server.database.tables.metadata import metadata

projects_table = Table(
    "projects",
    metadata,
    Column("id", Text, primary_key=True),
    Column("organization_id", Text, nullable=False),
    Column("name", Text, nullable=False),
    Column("short_name", Text, nullable=False),
    Column("goal", Text, nullable=False),
    Column("kind", Text, nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("created_by", Text, nullable=False),
    Column("uses_epics", Boolean, nullable=False, server_default=text("true")),
    Column("state", Text, nullable=False, server_default=text("'active'::text")),
    Column("archived_at", DateTime(timezone=True)),
    Column("deleted_at", DateTime(timezone=True)),
    UniqueConstraint("organization_id", "id", name="projects_organization_id_id_key"),
    UniqueConstraint(
        "organization_id", "short_name", name="projects_organization_id_short_name_key"
    ),
)

milestones_table = Table(
    "milestones",
    metadata,
    Column("id", Text, primary_key=True),
    Column("organization_id", Text, nullable=False),
    Column("project_id", Text, nullable=False),
    Column("name", Text, nullable=False),
    Column("due_on", Date),
    Column("done_at", DateTime(timezone=True)),
    Column("created_at", DateTime(timezone=True), nullable=False),
    ForeignKeyConstraint(
        ["organization_id", "project_id"],
        ["projects.organization_id", "projects.id"],
        name="milestones_organization_id_project_id_fkey",
    ),
    Index("milestones_by_project", "organization_id", "project_id"),
)

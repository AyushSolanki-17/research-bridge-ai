"""The tables of epics, as the newest migration leaves them."""

from sqlalchemy import (
    Boolean,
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

from research_bridge_server.database.tables.metadata import metadata

epics_table = Table(
    "epics",
    metadata,
    Column("id", Text, primary_key=True),
    Column("organization_id", Text, nullable=False),
    Column("project_id", Text, nullable=False),
    Column("number", Integer, nullable=False),
    Column("title", Text, nullable=False),
    Column("goal", Text, nullable=False),
    Column("done_when", Text, nullable=False),
    Column("stop_when", Text, nullable=False),
    Column("stopped", Boolean, nullable=False, server_default=text("false")),
    Column("stopped_reason", Text),
    Column("version", Integer, nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("created_by", Text, nullable=False),
    ForeignKeyConstraint(
        ["organization_id", "project_id"],
        ["projects.organization_id", "projects.id"],
        name="epics_organization_id_project_id_fkey",
    ),
    UniqueConstraint("project_id", "id", name="epics_project_id_id_key"),
    UniqueConstraint("project_id", "number", name="epics_project_id_number_key"),
    Index("epics_by_project", "organization_id", "project_id", "number"),
)

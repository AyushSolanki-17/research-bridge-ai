"""The tables of sprints, as the newest migration leaves them."""

from sqlalchemy import (
    Column,
    Date,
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

sprints_table = Table(
    "sprints",
    metadata,
    Column("id", Text, primary_key=True),
    Column("organization_id", Text, nullable=False),
    Column("project_id", Text, nullable=False),
    Column("title", Text, nullable=False),
    Column("goal", Text, nullable=False),
    Column("position", Integer, nullable=False),
    Column("start_date", Date),
    Column("end_date", Date),
    Column("plan_state", Text, nullable=False, server_default=text("'planned'")),
    Column("started_at", DateTime(timezone=True)),
    Column("finished_at", DateTime(timezone=True)),
    Column("parts", JSONB, nullable=False, server_default=text("'[]'::jsonb")),
    Column("created_at", DateTime(timezone=True), nullable=False),
    ForeignKeyConstraint(
        ["organization_id", "project_id"],
        ["projects.organization_id", "projects.id"],
        name="sprints_organization_id_project_id_fkey",
    ),
    UniqueConstraint("project_id", "id", name="sprints_project_id_id_key"),
    Index("sprints_by_project", "organization_id", "project_id"),
)

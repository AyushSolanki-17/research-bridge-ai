"""The tables of questions, as the newest migration leaves them."""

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

questions_table = Table(
    "questions",
    metadata,
    Column("id", Text, primary_key=True),
    Column("organization_id", Text, nullable=False),
    Column("project_id", Text, nullable=False),
    Column("text", Text, nullable=False),
    Column("state", Text, nullable=False),
    Column("scope", Text, nullable=False),
    Column("field", Text, nullable=False),
    Column("expected_output", Text, nullable=False),
    Column("assumptions", Text, nullable=False),
    Column("answer", Text),
    Column("answer_behind", JSONB, nullable=False, server_default=text("'[]'::jsonb")),
    Column("dropped_because", Text),
    Column("version", Integer, nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("created_by", Text, nullable=False),
    ForeignKeyConstraint(
        ["organization_id", "project_id"],
        ["projects.organization_id", "projects.id"],
        name="questions_organization_id_project_id_fkey",
    ),
    UniqueConstraint("project_id", "id", name="questions_project_id_id_key"),
    Index("questions_by_project", "organization_id", "project_id", "created_at", "id"),
)

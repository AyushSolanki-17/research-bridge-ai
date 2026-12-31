"""The tables of decisions, as the newest migration leaves them."""

from sqlalchemy import (
    Column,
    DateTime,
    ForeignKeyConstraint,
    Index,
    Table,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB

from research_bridge_server.database.tables.metadata import metadata

decisions_table = Table(
    "decisions",
    metadata,
    Column("id", Text, primary_key=True),
    Column("organization_id", Text, nullable=False),
    Column("project_id", Text, nullable=False),
    Column("question_id", Text),
    Column("text", Text, nullable=False),
    Column("reason", Text, nullable=False),
    Column("refused", JSONB, nullable=False),
    Column("decided_by", Text, nullable=False),
    Column("decided_on", DateTime(timezone=True), nullable=False),
    Column("replaces", Text),
    ForeignKeyConstraint(
        ["organization_id", "project_id"],
        ["projects.organization_id", "projects.id"],
        name="decisions_organization_id_project_id_fkey",
    ),
    UniqueConstraint("project_id", "id", name="decisions_project_id_id_key"),
    ForeignKeyConstraint(
        ["project_id", "question_id"],
        ["questions.project_id", "questions.id"],
        name="decisions_project_id_question_id_fkey",
    ),
    ForeignKeyConstraint(
        ["project_id", "replaces"],
        ["decisions.project_id", "decisions.id"],
        name="decisions_project_id_replaces_fkey",
    ),
    Index("decisions_by_project", "organization_id", "project_id", "decided_on", "id"),
    Index(
        "decisions_replaced_once",
        "replaces",
        unique=True,
        postgresql_where=text("(replaces IS NOT NULL)"),
    ),
)

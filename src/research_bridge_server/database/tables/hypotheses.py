"""The tables of hypotheses, as the newest migration leaves them."""

from sqlalchemy import (
    Column,
    DateTime,
    ForeignKeyConstraint,
    Index,
    Integer,
    Table,
    Text,
    UniqueConstraint,
)

from research_bridge_server.database.tables.metadata import metadata

hypotheses_table = Table(
    "hypotheses",
    metadata,
    Column("id", Text, primary_key=True),
    Column("organization_id", Text, nullable=False),
    Column("project_id", Text, nullable=False),
    Column("question_id", Text, nullable=False),
    Column("text", Text, nullable=False),
    Column("state", Text, nullable=False),
    Column("version", Integer, nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("created_by", Text, nullable=False),
    ForeignKeyConstraint(
        ["organization_id", "project_id"],
        ["projects.organization_id", "projects.id"],
        name="hypotheses_organization_id_project_id_fkey",
    ),
    UniqueConstraint("project_id", "id", name="hypotheses_project_id_id_key"),
    ForeignKeyConstraint(
        ["project_id", "question_id"],
        ["questions.project_id", "questions.id"],
        name="hypotheses_project_id_question_id_fkey",
    ),
    Index("hypotheses_by_project", "organization_id", "project_id", "created_at", "id"),
)

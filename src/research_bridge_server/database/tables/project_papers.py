"""The tables of project papers, as the newest migration leaves them."""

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
)
from sqlalchemy.dialects.postgresql import JSONB

from research_bridge_server.database.tables.metadata import metadata

project_papers_table = Table(
    "project_papers",
    metadata,
    Column("id", Text, primary_key=True),
    Column("organization_id", Text, nullable=False),
    Column("project_id", Text, nullable=False),
    Column("title", Text),
    Column("authors", JSONB, nullable=False),
    Column("year", Integer),
    Column("venue", Text),
    Column("doi", Text, nullable=False),
    Column("licence", Text),
    Column("source", Text, nullable=False),
    Column("record_id", Text, nullable=False),
    Column("fetched_at", DateTime(timezone=True), nullable=False),
    Column("question_id", Text),
    Column("added_at", DateTime(timezone=True), nullable=False),
    Column("version", Integer, nullable=False),
    Column("retracted", Boolean),
    Column("suggested_by", Text),
    ForeignKeyConstraint(
        ["organization_id", "project_id"],
        ["projects.organization_id", "projects.id"],
        name="project_papers_organization_id_project_id_fkey",
    ),
    UniqueConstraint("project_id", "doi", name="project_papers_project_id_doi_key"),
    UniqueConstraint("project_id", "id", name="project_papers_project_id_id_key"),
    ForeignKeyConstraint(
        ["project_id", "question_id"],
        ["questions.project_id", "questions.id"],
        name="project_papers_project_id_question_id_fkey",
    ),
    Index("project_papers_by_project", "organization_id", "project_id", "added_at", "id"),
)

paper_notes_table = Table(
    "paper_notes",
    metadata,
    Column("id", Text, primary_key=True),
    Column("organization_id", Text, nullable=False),
    Column("project_id", Text, nullable=False),
    Column("paper_id", Text, nullable=False),
    Column("text", Text, nullable=False),
    Column("page", Text),
    Column("made_by", Text, nullable=False),
    Column("made_at", DateTime(timezone=True), nullable=False),
    Column("version", Integer, nullable=False),
    ForeignKeyConstraint(
        ["organization_id", "project_id"],
        ["projects.organization_id", "projects.id"],
        name="paper_notes_organization_id_project_id_fkey",
    ),
    ForeignKeyConstraint(
        ["project_id", "paper_id"],
        ["project_papers.project_id", "project_papers.id"],
        name="paper_notes_project_id_paper_id_fkey",
        ondelete="CASCADE",
    ),
    Index("paper_notes_by_paper", "organization_id", "paper_id", "made_at", "id"),
)

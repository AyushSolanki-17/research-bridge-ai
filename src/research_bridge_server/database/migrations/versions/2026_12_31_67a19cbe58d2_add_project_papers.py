"""add project papers."""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision: str = "67a19cbe58d2"
down_revision: str | Sequence[str] | None = "abc98fe09d8d"


def upgrade() -> None:
    """Add project papers and separate notes."""
    op.create_table(
        "project_papers",
        sa.Column("id", sa.Text, primary_key=True),
        *_project_columns(),
        sa.Column("title", sa.Text),
        sa.Column("authors", JSONB, nullable=False),
        sa.Column("year", sa.Integer),
        sa.Column("venue", sa.Text),
        sa.Column("doi", sa.Text, nullable=False),
        sa.Column("licence", sa.Text),
        sa.Column("source", sa.Text, nullable=False),
        sa.Column("record_id", sa.Text, nullable=False),
        sa.Column("fetched_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("question_id", sa.Text),
        sa.Column("added_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("version", sa.Integer, nullable=False),
        sa.UniqueConstraint("project_id", "id"),
        sa.UniqueConstraint("project_id", "doi"),
        sa.ForeignKeyConstraint(
            ["project_id", "question_id"], ["questions.project_id", "questions.id"]
        ),
    )
    op.create_index(
        "project_papers_by_project",
        "project_papers",
        ["organization_id", "project_id", "added_at", "id"],
    )

    op.create_table(
        "paper_notes",
        sa.Column("id", sa.Text, primary_key=True),
        *_project_columns(),
        sa.Column("paper_id", sa.Text, nullable=False),
        sa.Column("text", sa.Text, nullable=False),
        sa.Column("page", sa.Text),
        sa.Column("made_by", sa.Text, nullable=False),
        sa.Column("made_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("version", sa.Integer, nullable=False),
        sa.ForeignKeyConstraint(
            ["project_id", "paper_id"],
            ["project_papers.project_id", "project_papers.id"],
            ondelete="CASCADE",
        ),
    )
    op.create_index(
        "paper_notes_by_paper",
        "paper_notes",
        ["organization_id", "paper_id", "made_at", "id"],
    )


def _project_columns() -> tuple[sa.schema.SchemaItem, ...]:
    """The organization and project of a record. The project must be in the organization."""
    return (
        sa.Column("organization_id", sa.Text, nullable=False),
        sa.Column("project_id", sa.Text, nullable=False),
        sa.ForeignKeyConstraint(
            ["organization_id", "project_id"], ["projects.organization_id", "projects.id"]
        ),
    )

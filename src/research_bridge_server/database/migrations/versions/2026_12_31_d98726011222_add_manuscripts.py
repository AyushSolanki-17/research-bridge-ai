"""add manuscripts."""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "d98726011222"
down_revision: str | Sequence[str] | None = "3a4c04705271"


def upgrade() -> None:
    """Add manuscripts, sections, section claims, and authors."""
    op.create_table(
        "manuscripts",
        sa.Column("id", sa.Text, primary_key=True),
        *_project_columns(),
        sa.Column("title", sa.Text, nullable=False),
        sa.Column("venue", sa.Text, nullable=False),
        sa.Column("state", sa.Text, nullable=False),
        sa.Column("milestone_id", sa.Text, sa.ForeignKey("milestones.id", ondelete="SET NULL")),
        sa.Column("version", sa.Integer, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_by", sa.Text, nullable=False),
        sa.UniqueConstraint("project_id", "id"),
        sa.CheckConstraint(
            "state IN ('writing', 'sent', 'accepted', 'rejected')",
            "manuscripts_state",
        ),
    )
    op.create_index(
        "manuscripts_by_project",
        "manuscripts",
        ["organization_id", "project_id", "created_at", "id"],
    )

    op.create_table(
        "manuscript_sections",
        sa.Column("id", sa.Text, primary_key=True),
        *_project_columns(),
        sa.Column("manuscript_id", sa.Text, nullable=False),
        sa.Column("name", sa.Text, nullable=False),
        sa.Column("position", sa.Integer, nullable=False),
        sa.Column("state", sa.Text, nullable=False),
        sa.UniqueConstraint("project_id", "id"),
        sa.ForeignKeyConstraint(
            ["project_id", "manuscript_id"],
            ["manuscripts.project_id", "manuscripts.id"],
            ondelete="CASCADE",
        ),
        sa.CheckConstraint(
            "state IN ('not_started', 'draft', 'ready')",
            "manuscript_sections_state",
        ),
    )
    op.create_index(
        "manuscript_sections_by_manuscript",
        "manuscript_sections",
        ["organization_id", "manuscript_id", "position", "id"],
    )

    op.create_table(
        "manuscript_section_claims",
        *_project_columns(),
        sa.Column("section_id", sa.Text, nullable=False),
        sa.Column("claim_id", sa.Text, nullable=False),
        sa.PrimaryKeyConstraint("section_id", "claim_id"),
        sa.ForeignKeyConstraint(
            ["project_id", "section_id"],
            ["manuscript_sections.project_id", "manuscript_sections.id"],
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["project_id", "claim_id"],
            ["claims.project_id", "claims.id"],
            ondelete="CASCADE",
        ),
    )

    op.create_table(
        "manuscript_authors",
        sa.Column("id", sa.Text, primary_key=True),
        *_project_columns(),
        sa.Column("manuscript_id", sa.Text, nullable=False),
        sa.Column("name", sa.Text, nullable=False),
        sa.Column("position", sa.Integer, nullable=False),
        sa.Column("role", sa.Text, nullable=False),
        sa.ForeignKeyConstraint(
            ["project_id", "manuscript_id"],
            ["manuscripts.project_id", "manuscripts.id"],
            ondelete="CASCADE",
        ),
    )
    op.create_index(
        "manuscript_authors_by_manuscript",
        "manuscript_authors",
        ["organization_id", "manuscript_id", "position", "id"],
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

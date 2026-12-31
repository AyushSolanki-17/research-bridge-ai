"""The tables of manuscripts, as the newest migration leaves them."""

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

manuscripts_table = Table(
    "manuscripts",
    metadata,
    Column("id", Text, primary_key=True),
    Column("organization_id", Text, nullable=False),
    Column("project_id", Text, nullable=False),
    Column("title", Text, nullable=False),
    Column("venue", Text, nullable=False),
    Column("state", Text, nullable=False),
    Column("milestone_id", Text),
    Column("version", Integer, nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("created_by", Text, nullable=False),
    ForeignKeyConstraint(
        ["milestone_id"],
        ["milestones.id"],
        name="manuscripts_milestone_id_fkey",
        ondelete="SET NULL",
    ),
    ForeignKeyConstraint(
        ["organization_id", "project_id"],
        ["projects.organization_id", "projects.id"],
        name="manuscripts_organization_id_project_id_fkey",
    ),
    UniqueConstraint("project_id", "id", name="manuscripts_project_id_id_key"),
    Index("manuscripts_by_project", "organization_id", "project_id", "created_at", "id"),
)

manuscript_sections_table = Table(
    "manuscript_sections",
    metadata,
    Column("id", Text, primary_key=True),
    Column("organization_id", Text, nullable=False),
    Column("project_id", Text, nullable=False),
    Column("manuscript_id", Text, nullable=False),
    Column("name", Text, nullable=False),
    Column("position", Integer, nullable=False),
    Column("state", Text, nullable=False),
    ForeignKeyConstraint(
        ["organization_id", "project_id"],
        ["projects.organization_id", "projects.id"],
        name="manuscript_sections_organization_id_project_id_fkey",
    ),
    UniqueConstraint("project_id", "id", name="manuscript_sections_project_id_id_key"),
    ForeignKeyConstraint(
        ["project_id", "manuscript_id"],
        ["manuscripts.project_id", "manuscripts.id"],
        name="manuscript_sections_project_id_manuscript_id_fkey",
        ondelete="CASCADE",
    ),
    Index(
        "manuscript_sections_by_manuscript", "organization_id", "manuscript_id", "position", "id"
    ),
)

manuscript_authors_table = Table(
    "manuscript_authors",
    metadata,
    Column("id", Text, primary_key=True),
    Column("organization_id", Text, nullable=False),
    Column("project_id", Text, nullable=False),
    Column("manuscript_id", Text, nullable=False),
    Column("name", Text, nullable=False),
    Column("position", Integer, nullable=False),
    Column("role", Text, nullable=False),
    ForeignKeyConstraint(
        ["organization_id", "project_id"],
        ["projects.organization_id", "projects.id"],
        name="manuscript_authors_organization_id_project_id_fkey",
    ),
    ForeignKeyConstraint(
        ["project_id", "manuscript_id"],
        ["manuscripts.project_id", "manuscripts.id"],
        name="manuscript_authors_project_id_manuscript_id_fkey",
        ondelete="CASCADE",
    ),
    Index("manuscript_authors_by_manuscript", "organization_id", "manuscript_id", "position", "id"),
)

manuscript_section_claims_table = Table(
    "manuscript_section_claims",
    metadata,
    Column("organization_id", Text, nullable=False),
    Column("project_id", Text, nullable=False),
    Column("section_id", Text, primary_key=True),
    Column("claim_id", Text, primary_key=True),
    ForeignKeyConstraint(
        ["organization_id", "project_id"],
        ["projects.organization_id", "projects.id"],
        name="manuscript_section_claims_organization_id_project_id_fkey",
    ),
    ForeignKeyConstraint(
        ["project_id", "claim_id"],
        ["claims.project_id", "claims.id"],
        name="manuscript_section_claims_project_id_claim_id_fkey",
        ondelete="CASCADE",
    ),
    ForeignKeyConstraint(
        ["project_id", "section_id"],
        ["manuscript_sections.project_id", "manuscript_sections.id"],
        name="manuscript_section_claims_project_id_section_id_fkey",
        ondelete="CASCADE",
    ),
)

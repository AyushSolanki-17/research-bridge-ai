"""The tables of claims, as the newest migration leaves them."""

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

claims_table = Table(
    "claims",
    metadata,
    Column("id", Text, primary_key=True),
    Column("organization_id", Text, nullable=False),
    Column("project_id", Text, nullable=False),
    Column("text", Text, nullable=False),
    Column("question_id", Text),
    Column("state", Text, nullable=False),
    Column("version", Integer, nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("created_by", Text, nullable=False),
    Column("suggested_by", Text),
    ForeignKeyConstraint(
        ["organization_id", "project_id"],
        ["projects.organization_id", "projects.id"],
        name="claims_organization_id_project_id_fkey",
    ),
    UniqueConstraint("project_id", "id", name="claims_project_id_id_key"),
    ForeignKeyConstraint(
        ["project_id", "question_id"],
        ["questions.project_id", "questions.id"],
        name="claims_project_id_question_id_fkey",
    ),
    Index("claims_by_project", "organization_id", "project_id", "created_at", "id"),
)

claim_proofs_table = Table(
    "claim_proofs",
    metadata,
    Column("id", Text, primary_key=True),
    Column("organization_id", Text, nullable=False),
    Column("project_id", Text, nullable=False),
    Column("claim_id", Text, nullable=False),
    Column("kind", Text, nullable=False),
    Column("target_id", Text, nullable=False),
    Column("meaning", Text, nullable=False),
    Column("value_when_linked", Text),
    Column("quote", Text),
    Column("page", Text),
    Column("checked_at", DateTime(timezone=True), nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("created_by", Text, nullable=False),
    ForeignKeyConstraint(
        ["organization_id", "project_id"],
        ["projects.organization_id", "projects.id"],
        name="claim_proofs_organization_id_project_id_fkey",
    ),
    ForeignKeyConstraint(
        ["project_id", "claim_id"],
        ["claims.project_id", "claims.id"],
        name="claim_proofs_project_id_claim_id_fkey",
    ),
    Index("claim_proofs_by_claim", "organization_id", "claim_id", "created_at", "id"),
    Index("claim_proofs_by_target", "organization_id", "kind", "target_id"),
)

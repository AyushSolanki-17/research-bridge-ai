"""add claims and proofs."""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "3a4c04705271"
down_revision: str | Sequence[str] | None = "74fcecc047c2"


def upgrade() -> None:
    """Add claims, proofs, and optional retraction status on project papers."""
    op.add_column("project_papers", sa.Column("retracted", sa.Boolean))

    op.create_table(
        "claims",
        sa.Column("id", sa.Text, primary_key=True),
        *_project_columns(),
        sa.Column("text", sa.Text, nullable=False),
        sa.Column("question_id", sa.Text),
        sa.Column("state", sa.Text, nullable=False),
        sa.Column("version", sa.Integer, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_by", sa.Text, nullable=False),
        sa.UniqueConstraint("project_id", "id"),
        sa.ForeignKeyConstraint(
            ["project_id", "question_id"], ["questions.project_id", "questions.id"]
        ),
        sa.CheckConstraint(
            "state IN ('draft', 'supported', 'disputed', 'withdrawn')", "claims_state"
        ),
    )
    op.create_index(
        "claims_by_project",
        "claims",
        ["organization_id", "project_id", "created_at", "id"],
    )

    op.create_table(
        "claim_proofs",
        sa.Column("id", sa.Text, primary_key=True),
        *_project_columns(),
        sa.Column("claim_id", sa.Text, nullable=False),
        sa.Column("kind", sa.Text, nullable=False),
        sa.Column("target_id", sa.Text, nullable=False),
        sa.Column("meaning", sa.Text, nullable=False),
        sa.Column("value_when_linked", sa.Text),
        sa.Column("quote", sa.Text),
        sa.Column("page", sa.Text),
        sa.Column("checked_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_by", sa.Text, nullable=False),
        sa.ForeignKeyConstraint(["project_id", "claim_id"], ["claims.project_id", "claims.id"]),
        sa.CheckConstraint("kind IN ('paper', 'run')", "claim_proofs_kind"),
        sa.CheckConstraint(
            "meaning IN ('supports', 'partly_supports', 'speaks_against')",
            "claim_proofs_meaning",
        ),
    )
    op.create_index(
        "claim_proofs_by_claim",
        "claim_proofs",
        ["organization_id", "claim_id", "created_at", "id"],
    )
    op.create_index(
        "claim_proofs_by_target",
        "claim_proofs",
        ["organization_id", "kind", "target_id"],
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

"""add run_answer table and recount summary on run."""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "d1e2f3a4b5c6"
down_revision: str | Sequence[str] | None = "c7d2e9f0a1b2"


def upgrade() -> None:
    """Add run_answer table and run.recount column."""
    op.add_column("run", sa.Column("recount", postgresql.JSONB))

    op.create_table(
        "run_answer",
        sa.Column("id", sa.Text, primary_key=True),
        sa.Column("organization_id", sa.Text, nullable=False),
        sa.Column("project_id", sa.Text, nullable=False),
        sa.Column("run_id", sa.Text, nullable=False),
        sa.Column("document_id", sa.Text, nullable=False),
        sa.Column("sequence", sa.Integer, nullable=False),
        sa.Column("predicted", sa.Text),
        sa.Column("expected", sa.Text),
        sa.Column("is_right", sa.Boolean),
        sa.Column(
            "is_repeated",
            sa.Boolean,
            nullable=False,
            server_default=sa.text("false"),
        ),
        sa.Column(
            "is_missing",
            sa.Boolean,
            nullable=False,
            server_default=sa.text("false"),
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["organization_id", "run_id"], ["run.organization_id", "run.id"]),
    )
    op.create_index(
        "run_answer_by_run",
        "run_answer",
        ["organization_id", "run_id", "sequence"],
    )
    op.create_index(
        "run_answer_by_doc",
        "run_answer",
        ["organization_id", "run_id", "document_id"],
    )

"""add research records."""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision: str = "abc98fe09d8d"
down_revision: str | Sequence[str] | None = "4723d6aea6b8"


def upgrade() -> None:
    """Add research questions, hypotheses and decisions."""
    op.create_table(
        "questions",
        sa.Column("id", sa.Text, primary_key=True),
        *_project_columns(),
        sa.Column("text", sa.Text, nullable=False),
        sa.Column("state", sa.Text, nullable=False),
        sa.Column("scope", sa.Text, nullable=False),
        sa.Column("field", sa.Text, nullable=False),
        sa.Column("expected_output", sa.Text, nullable=False),
        sa.Column("assumptions", sa.Text, nullable=False),
        sa.Column("answer", sa.Text),
        sa.Column("dropped_because", sa.Text),
        sa.Column("version", sa.Integer, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_by", sa.Text, nullable=False),
        sa.UniqueConstraint("project_id", "id"),
        sa.CheckConstraint("state IN ('open', 'answered', 'dropped')", "questions_state"),
        sa.CheckConstraint(
            "state <> 'answered' OR (answer IS NOT NULL AND btrim(answer) <> '')",
            "questions_answered_needs_answer",
        ),
        sa.CheckConstraint(
            "state <> 'dropped' OR (dropped_because IS NOT NULL AND btrim(dropped_because) <> '')",
            "questions_dropped_needs_reason",
        ),
    )
    op.create_index(
        "questions_by_project",
        "questions",
        ["organization_id", "project_id", "created_at", "id"],
    )

    op.create_table(
        "hypotheses",
        sa.Column("id", sa.Text, primary_key=True),
        *_project_columns(),
        sa.Column("question_id", sa.Text, nullable=False),
        sa.Column("text", sa.Text, nullable=False),
        sa.Column("state", sa.Text, nullable=False),
        sa.Column("version", sa.Integer, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_by", sa.Text, nullable=False),
        sa.UniqueConstraint("project_id", "id"),
        sa.ForeignKeyConstraint(
            ["project_id", "question_id"], ["questions.project_id", "questions.id"]
        ),
        sa.CheckConstraint(
            "state IN ('untested', 'supported', 'not_supported', 'unclear')",
            "hypotheses_state",
        ),
    )
    op.create_index(
        "hypotheses_by_project",
        "hypotheses",
        ["organization_id", "project_id", "created_at", "id"],
    )

    op.create_table(
        "decisions",
        sa.Column("id", sa.Text, primary_key=True),
        *_project_columns(),
        sa.Column("question_id", sa.Text),
        sa.Column("text", sa.Text, nullable=False),
        sa.Column("reason", sa.Text, nullable=False),
        sa.Column("refused", JSONB, nullable=False),
        sa.Column("decided_by", sa.Text, nullable=False),
        sa.Column("decided_on", sa.DateTime(timezone=True), nullable=False),
        sa.Column("replaces", sa.Text),
        sa.UniqueConstraint("project_id", "id"),
        sa.ForeignKeyConstraint(
            ["project_id", "question_id"], ["questions.project_id", "questions.id"]
        ),
        sa.ForeignKeyConstraint(
            ["project_id", "replaces"], ["decisions.project_id", "decisions.id"]
        ),
        sa.CheckConstraint("btrim(reason) <> ''", "decisions_reason_not_empty"),
    )
    op.create_index(
        "decisions_by_project",
        "decisions",
        ["organization_id", "project_id", "decided_on", "id"],
    )
    op.create_index(
        "decisions_replaced_once",
        "decisions",
        ["replaces"],
        unique=True,
        postgresql_where=sa.text("replaces IS NOT NULL"),
    )
    op.execute("""
        CREATE FUNCTION refuse_decision_change() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            RAISE EXCEPTION 'A decision is never changed or deleted. Replace it instead.';
        END $$
    """)
    op.execute("""
        CREATE TRIGGER decisions_are_final
        BEFORE UPDATE OR DELETE OR TRUNCATE ON decisions
        FOR EACH STATEMENT EXECUTE FUNCTION refuse_decision_change()
    """)


def _project_columns() -> tuple[sa.schema.SchemaItem, ...]:
    """The organization and project of a record. The project must be in the organization."""
    return (
        sa.Column("organization_id", sa.Text, nullable=False),
        sa.Column("project_id", sa.Text, nullable=False),
        sa.ForeignKeyConstraint(
            ["organization_id", "project_id"], ["projects.organization_id", "projects.id"]
        ),
    )

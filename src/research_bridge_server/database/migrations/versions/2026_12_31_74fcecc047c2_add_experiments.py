"""add experiments."""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision: str = "74fcecc047c2"
down_revision: str | Sequence[str] | None = "c8ab97704c13"


def upgrade() -> None:
    """Add experiments and immutable saved plan versions."""
    op.create_table(
        "experiments",
        sa.Column("id", sa.Text, primary_key=True),
        *_project_columns(),
        sa.Column("title", sa.Text, nullable=False),
        sa.Column("goal", sa.Text, nullable=False),
        sa.Column("hypothesis_id", sa.Text),
        sa.Column("method", sa.Text, nullable=False),
        sa.Column("data", JSONB, nullable=False),
        sa.Column("settings", sa.Text, nullable=False),
        sa.Column("measures", JSONB, nullable=False),
        sa.Column("state", sa.Text, nullable=False),
        sa.Column("outcome", sa.Text),
        sa.Column("conclusion", sa.Text),
        sa.Column("plan_version", sa.Integer, nullable=False),
        sa.Column("version", sa.Integer, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_by", sa.Text, nullable=False),
        sa.UniqueConstraint("project_id", "id"),
        sa.ForeignKeyConstraint(
            ["project_id", "hypothesis_id"], ["hypotheses.project_id", "hypotheses.id"]
        ),
        sa.CheckConstraint("state IN ('planned', 'running', 'concluded')", "experiments_state"),
        sa.CheckConstraint(
            "outcome IS NULL OR outcome IN ('supports', 'does_not_support', 'unclear', 'failed')",
            "experiments_outcome",
        ),
    )
    op.create_index(
        "experiments_by_project",
        "experiments",
        ["organization_id", "project_id", "created_at", "id"],
    )

    op.create_table(
        "experiment_plan_versions",
        sa.Column("id", sa.BigInteger, sa.Identity(always=True), primary_key=True),
        *_project_columns(),
        sa.Column("experiment_id", sa.Text, nullable=False),
        sa.Column("plan_version", sa.Integer, nullable=False),
        sa.Column("snapshot", JSONB, nullable=False),
        sa.Column("saved_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("saved_by", sa.Text, nullable=False),
        sa.UniqueConstraint("experiment_id", "plan_version"),
        sa.ForeignKeyConstraint(
            ["project_id", "experiment_id"], ["experiments.project_id", "experiments.id"]
        ),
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

"""add runs, run events, run results, versions, and files."""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "b4e8f1a2c3d4"
down_revision: str | Sequence[str] | None = "4d474dce7e65"


def upgrade() -> None:
    """Create run tracking tables."""
    op.create_table(
        "run",
        sa.Column("id", sa.Text, primary_key=True),
        sa.Column("organization_id", sa.Text, nullable=False),
        sa.Column("project_id", sa.Text, nullable=False),
        sa.Column("number", sa.Integer, nullable=False),
        sa.Column("state", sa.Text, nullable=False),
        sa.Column("ticket_id", sa.Text),
        sa.Column("experiment_id", sa.Text),
        sa.Column("commit", sa.Text),
        sa.Column(
            "has_uncommitted_changes",
            sa.Boolean,
            nullable=False,
            server_default=sa.text("false"),
        ),
        sa.Column(
            "changed_files",
            postgresql.JSONB,
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
        sa.Column("seed", sa.Integer),
        sa.Column(
            "settings",
            postgresql.JSONB,
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column(
            "environment",
            postgresql.JSONB,
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column("computer", sa.Text),
        sa.Column("sent_by", sa.Text, nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ended_at", sa.DateTime(timezone=True)),
        sa.Column("last_signal_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("invalidated_reason", sa.Text),
        sa.Column("invalidated_at", sa.DateTime(timezone=True)),
        sa.Column("created_by", sa.Text, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("project_id", "number"),
        sa.UniqueConstraint("project_id", "id"),
        sa.UniqueConstraint("organization_id", "id"),
        sa.CheckConstraint(
            "ticket_id IS NOT NULL OR experiment_id IS NOT NULL",
            "run_has_parent",
        ),
        sa.CheckConstraint(
            "state IN ('running', 'finished', 'failed', 'not_valid')",
            "run_state",
        ),
        sa.CheckConstraint(
            "sent_by IN ('counted_again', 'sent_by_script',"
            " 'reported_by_agent', 'typed_by_person')",
            "run_sent_by",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "project_id"], ["projects.organization_id", "projects.id"]
        ),
        sa.ForeignKeyConstraint(["project_id", "ticket_id"], ["tickets.project_id", "tickets.id"]),
        sa.ForeignKeyConstraint(
            ["project_id", "experiment_id"], ["experiments.project_id", "experiments.id"]
        ),
    )
    op.create_index(
        "run_by_project",
        "run",
        ["organization_id", "project_id", "number"],
    )
    op.create_index(
        "run_by_experiment",
        "run",
        ["organization_id", "experiment_id"],
    )
    op.create_index(
        "run_by_ticket",
        "run",
        ["organization_id", "ticket_id"],
    )

    op.create_table(
        "run_event",
        sa.Column("id", sa.Text, primary_key=True),
        sa.Column("organization_id", sa.Text, nullable=False),
        sa.Column("project_id", sa.Text, nullable=False),
        sa.Column("run_id", sa.Text, nullable=False),
        sa.Column("number", sa.Integer, nullable=False),
        sa.Column("kind", sa.Text, nullable=False),
        sa.Column("name", sa.Text),
        sa.Column("step", sa.Integer),
        sa.Column("value", sa.Float),
        sa.Column(
            "payload",
            postgresql.JSONB,
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column("at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("run_id", "number"),
        sa.ForeignKeyConstraint(["organization_id", "run_id"], ["run.organization_id", "run.id"]),
    )
    op.create_index(
        "run_event_by_run",
        "run_event",
        ["organization_id", "run_id", "number"],
    )
    op.create_index(
        "run_event_series",
        "run_event",
        ["organization_id", "run_id", "kind", "name", "step", "number"],
    )

    op.create_table(
        "run_result",
        sa.Column("id", sa.Text, primary_key=True),
        sa.Column("organization_id", sa.Text, nullable=False),
        sa.Column("project_id", sa.Text, nullable=False),
        sa.Column("run_id", sa.Text, nullable=False),
        sa.Column("name", sa.Text, nullable=False),
        sa.Column("value", sa.Text, nullable=False),
        sa.Column("unit", sa.Text),
        sa.Column("source", sa.Text, nullable=False),
        sa.Column("correct_count", sa.Integer),
        sa.Column("total_count", sa.Integer),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("run_id", "name"),
        sa.UniqueConstraint("organization_id", "id"),
        sa.CheckConstraint(
            "source IN ('counted_again', 'sent_by_script', 'reported_by_agent', 'typed_by_person')",
            "run_result_source",
        ),
        sa.ForeignKeyConstraint(["organization_id", "run_id"], ["run.organization_id", "run.id"]),
    )
    op.create_index(
        "run_result_by_project_name",
        "run_result",
        ["organization_id", "project_id", "name"],
    )

    op.create_table(
        "run_result_version",
        sa.Column("id", sa.Text, primary_key=True),
        sa.Column("organization_id", sa.Text, nullable=False),
        sa.Column("result_id", sa.Text, nullable=False),
        sa.Column("version_number", sa.Integer, nullable=False),
        sa.Column("value", sa.Text, nullable=False),
        sa.Column("source", sa.Text, nullable=False),
        sa.Column("reason", sa.Text),
        sa.Column("at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("result_id", "version_number"),
        sa.CheckConstraint(
            "source IN ('counted_again', 'sent_by_script', 'reported_by_agent', 'typed_by_person')",
            "run_result_version_source",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "result_id"],
            ["run_result.organization_id", "run_result.id"],
        ),
    )
    op.create_index(
        "run_result_version_by_result",
        "run_result_version",
        ["organization_id", "result_id", "version_number"],
    )

    op.create_table(
        "run_file",
        sa.Column("id", sa.Text, primary_key=True),
        sa.Column("organization_id", sa.Text, nullable=False),
        sa.Column("project_id", sa.Text, nullable=False),
        sa.Column("run_id", sa.Text, nullable=False),
        sa.Column("name", sa.Text, nullable=False),
        sa.Column("size", sa.BigInteger, nullable=False),
        sa.Column("sha256", sa.Text, nullable=False),
        sa.Column("place", sa.Text, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("run_id", "name", "sha256"),
        sa.ForeignKeyConstraint(["organization_id", "run_id"], ["run.organization_id", "run.id"]),
    )
    op.create_index(
        "run_file_by_run",
        "run_file",
        ["organization_id", "run_id"],
    )

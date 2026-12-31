"""add tickets."""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision: str = "4723d6aea6b8"
down_revision: str | Sequence[str] | None = "50f5bac89f53"


def upgrade() -> None:
    """Add sprints, tickets, what they need, and their history."""
    op.create_table(
        "sprints",
        sa.Column("id", sa.Text, primary_key=True),
        *_project_columns(),
        sa.Column("title", sa.Text, nullable=False),
        sa.Column("goal", sa.Text, nullable=False),
        sa.Column("position", sa.Integer, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("project_id", "id"),
    )
    op.create_index("sprints_by_project", "sprints", ["organization_id", "project_id"])

    op.create_table(
        "tickets",
        sa.Column("id", sa.Text, primary_key=True),
        *_project_columns(),
        sa.Column("number", sa.Integer, nullable=False),
        sa.Column("title", sa.Text, nullable=False),
        sa.Column("description", sa.Text, nullable=False),
        sa.Column("side", sa.Text, nullable=False),
        sa.Column("checks", sa.ARRAY(sa.Text), nullable=False),
        sa.Column("priority", sa.Text, nullable=False),
        sa.Column("reason", sa.Text, nullable=False),
        sa.Column("parent_id", sa.Text),
        sa.Column("sprint_id", sa.Text),
        sa.Column("state", sa.Text, nullable=False),
        sa.Column("state_since", sa.DateTime(timezone=True), nullable=False),
        sa.Column("block_note", sa.Text),
        sa.Column("blocked_since", sa.DateTime(timezone=True)),
        sa.Column("position", sa.Integer, nullable=False),
        sa.Column("version", sa.Integer, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_by", sa.Text, nullable=False),
        sa.UniqueConstraint("project_id", "number"),
        # Lets a link prove that both of its ends are in the same project.
        sa.UniqueConstraint("project_id", "id"),
        sa.ForeignKeyConstraint(["project_id", "parent_id"], ["tickets.project_id", "tickets.id"]),
        sa.ForeignKeyConstraint(["project_id", "sprint_id"], ["sprints.project_id", "sprints.id"]),
        sa.CheckConstraint("side IN ('research', 'engineering', 'shared')", "tickets_side"),
        sa.CheckConstraint("priority IN ('high', 'normal', 'low')", "tickets_priority"),
        sa.CheckConstraint("state IN ('todo', 'in_progress', 'review', 'done')", "tickets_state"),
    )
    op.create_index("tickets_by_project", "tickets", ["organization_id", "project_id"])

    op.create_table(
        "ticket_needs",
        *_project_columns(),
        sa.Column("ticket_id", sa.Text, nullable=False),
        sa.Column("needed_id", sa.Text, nullable=False),
        sa.PrimaryKeyConstraint("ticket_id", "needed_id"),
        sa.ForeignKeyConstraint(["project_id", "ticket_id"], ["tickets.project_id", "tickets.id"]),
        sa.ForeignKeyConstraint(["project_id", "needed_id"], ["tickets.project_id", "tickets.id"]),
    )
    op.create_index("ticket_needs_by_project", "ticket_needs", ["organization_id", "project_id"])

    op.create_table(
        "ticket_history",
        sa.Column("id", sa.BigInteger, sa.Identity(always=True), primary_key=True),
        *_project_columns(),
        sa.Column("ticket_id", sa.Text, sa.ForeignKey("tickets.id")),
        sa.Column("sprint_id", sa.Text, sa.ForeignKey("sprints.id")),
        sa.Column("at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("person_id", sa.Text, nullable=False),
        sa.Column("kind", sa.Text, nullable=False),
        sa.Column("text", sa.Text, nullable=False),
        sa.Column("changes", JSONB, nullable=False),
        sa.CheckConstraint("num_nonnulls(ticket_id, sprint_id) = 1", "ticket_history_subject"),
    )
    op.create_index("ticket_history_by_ticket", "ticket_history", ["ticket_id", "id"])
    op.create_index("ticket_history_by_organization", "ticket_history", ["organization_id", "id"])
    op.execute("""
        CREATE FUNCTION refuse_history_change() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            RAISE EXCEPTION 'History is never changed or deleted. Add a new line.';
        END $$
    """)
    op.execute("""
        CREATE TRIGGER ticket_history_is_final
        BEFORE UPDATE OR DELETE OR TRUNCATE ON ticket_history
        FOR EACH STATEMENT EXECUTE FUNCTION refuse_history_change()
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

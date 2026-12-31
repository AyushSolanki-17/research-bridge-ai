"""add project lifecycle state."""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "4d474dce7e65"
down_revision: str | Sequence[str] | None = "dd57bb3d62d6"


def upgrade() -> None:
    """Add state, archived_at, and deleted_at columns to projects."""
    op.add_column(
        "projects",
        sa.Column("state", sa.Text, nullable=False, server_default=sa.text("'active'")),
    )
    op.add_column("projects", sa.Column("archived_at", sa.DateTime(timezone=True)))
    op.add_column("projects", sa.Column("deleted_at", sa.DateTime(timezone=True)))
    op.create_check_constraint(
        "projects_state",
        "projects",
        "state IN ('active', 'archived', 'deleted')",
    )

"""add changed files and clash warnings to agent tasks."""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision: str = "d4e5f6a7b8c9"
down_revision: str | Sequence[str] | None = "c3d4e5f6a7b8"


def upgrade() -> None:
    """Add changed_files and file_warnings columns on agent_tasks."""
    op.add_column(
        "agent_tasks",
        sa.Column("changed_files", JSONB, nullable=False, server_default=sa.text("'[]'::jsonb")),
    )
    op.add_column(
        "agent_tasks",
        sa.Column("file_warnings", JSONB, nullable=False, server_default=sa.text("'[]'::jsonb")),
    )

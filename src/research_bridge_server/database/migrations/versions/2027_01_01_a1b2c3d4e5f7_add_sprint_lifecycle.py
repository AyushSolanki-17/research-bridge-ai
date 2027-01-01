"""Add sprint dates, plan state, lifecycle timestamps and fixed PR parts."""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision: str = "a1b2c3d4e5f7"
down_revision: str | Sequence[str] | None = "a9b8c7d6e5f4"


def upgrade() -> None:
    """Add lifecycle fields and fixed parts to sprints."""
    op.add_column("sprints", sa.Column("start_date", sa.Date))
    op.add_column("sprints", sa.Column("end_date", sa.Date))
    op.add_column(
        "sprints",
        sa.Column("plan_state", sa.Text, nullable=False, server_default=sa.text("'planned'")),
    )
    op.add_column("sprints", sa.Column("started_at", sa.DateTime(timezone=True)))
    op.add_column("sprints", sa.Column("finished_at", sa.DateTime(timezone=True)))
    op.add_column(
        "sprints",
        sa.Column("parts", JSONB, nullable=False, server_default=sa.text("'[]'::jsonb")),
    )

"""SQLAlchemy Core storage for agent research suggestions."""

from typing import Any

from sqlalchemy import (
    Column,
    Connection,
    DateTime,
    MetaData,
    Table,
    Text,
    and_,
    insert,
    select,
    update,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.engine import RowMapping

from research_bridge_server.suggestions.models import Suggestion, SuggestionKind, SuggestionState

_METADATA = MetaData()

SUGGESTIONS = Table(
    "agent_suggestions",
    _METADATA,
    Column("id", Text, primary_key=True),
    Column("organization_id", Text, nullable=False),
    Column("project_id", Text, nullable=False),
    Column("task_id", Text, nullable=False),
    Column("kind", Text, nullable=False),
    Column("text", Text, nullable=False),
    Column("reason", Text, nullable=False),
    Column("sources", JSONB, nullable=False),
    Column("agent_name", Text, nullable=False),
    Column("agent_model", Text, nullable=False),
    Column("state", Text, nullable=False),
    Column("refusal_reason", Text),
    Column("created_record_id", Text),
    Column("decided_by", Text),
    Column("decided_at", DateTime(timezone=True)),
    Column("created_at", DateTime(timezone=True), nullable=False),
)


class SuggestionStore:
    """Organization-scoped storage for agent suggestions."""

    def __init__(self, connection: Connection, organization_id: str) -> None:
        self._conn = connection
        self._org = organization_id

    def add(self, item: Suggestion) -> None:
        """Insert a pending suggestion."""
        self._conn.execute(
            insert(SUGGESTIONS).values(
                id=item.id,
                organization_id=self._org,
                project_id=item.project_id,
                task_id=item.task_id,
                kind=item.kind.value,
                text=item.text,
                reason=item.reason,
                sources=list(item.sources),
                agent_name=item.agent,
                agent_model=item.model,
                state=item.state.value,
                refusal_reason=item.refusal_reason,
                created_record_id=item.created_record_id,
                decided_by=item.decided_by,
                decided_at=item.decided_at,
                created_at=item.created_at,
            )
        )

    def find(self, suggestion_id: str, *, lock: bool = False) -> Suggestion | None:
        """Find one suggestion in this organization, optionally locking it."""
        query = select(SUGGESTIONS).where(
            SUGGESTIONS.c.organization_id == self._org,
            SUGGESTIONS.c.id == suggestion_id,
        )
        if lock:
            query = query.with_for_update()
        row = self._conn.execute(query).mappings().first()
        return _to_suggestion(row) if row else None

    def list_for_project(
        self, project_id: str, state: SuggestionState | None = None
    ) -> list[Suggestion]:
        """List suggestions for one project, oldest first."""
        conditions: list[Any] = [
            SUGGESTIONS.c.organization_id == self._org,
            SUGGESTIONS.c.project_id == project_id,
        ]
        if state is not None:
            conditions.append(SUGGESTIONS.c.state == state.value)
        rows = (
            self._conn.execute(
                select(SUGGESTIONS)
                .where(and_(*conditions))
                .order_by(SUGGESTIONS.c.created_at.asc())
            )
            .mappings()
            .all()
        )
        return [_to_suggestion(row) for row in rows]

    def list_pending(self) -> list[Suggestion]:
        """List all pending suggestions in this organization, oldest first."""
        rows = (
            self._conn.execute(
                select(SUGGESTIONS)
                .where(
                    SUGGESTIONS.c.organization_id == self._org,
                    SUGGESTIONS.c.state == SuggestionState.PENDING.value,
                )
                .order_by(SUGGESTIONS.c.created_at.asc())
            )
            .mappings()
            .all()
        )
        return [_to_suggestion(row) for row in rows]

    def mark_decided(self, suggestion_id: str, **values: object) -> None:
        """Record accept or refuse outcome on a pending suggestion."""
        cleaned = {
            key: (val.value if isinstance(val, SuggestionState) else val)
            for key, val in values.items()
        }
        self._conn.execute(
            update(SUGGESTIONS)
            .where(SUGGESTIONS.c.organization_id == self._org, SUGGESTIONS.c.id == suggestion_id)
            .values(**cleaned)
        )


def _to_suggestion(row: RowMapping) -> Suggestion:
    return Suggestion(
        id=str(row["id"]),
        organization_id=str(row["organization_id"]),
        project_id=str(row["project_id"]),
        task_id=str(row["task_id"]),
        kind=SuggestionKind(str(row["kind"])),
        text=str(row["text"]),
        reason=str(row["reason"]),
        sources=tuple(str(item) for item in (row["sources"] or [])),
        agent=str(row["agent_name"]),
        model=str(row["agent_model"]),
        state=SuggestionState(str(row["state"])),
        refusal_reason=str(row["refusal_reason"]) if row["refusal_reason"] is not None else None,
        created_record_id=(
            str(row["created_record_id"]) if row["created_record_id"] is not None else None
        ),
        decided_by=str(row["decided_by"]) if row["decided_by"] is not None else None,
        decided_at=row["decided_at"],
        created_at=row["created_at"],
    )

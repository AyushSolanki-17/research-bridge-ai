"""Reads and writes decisions."""

from collections.abc import Sequence
from typing import Any

from sqlalchemy import Connection, Row, Select, select
from sqlalchemy.dialects.postgresql import insert as insert_or_skip

from research_bridge_server.database.queries import is_one_of
from research_bridge_server.database.tables.decisions import decisions_table
from research_bridge_server.decisions.models import Decision, RefusedOption


class DecisionRepository:
    """Decisions of one organization."""

    def __init__(self, connection: Connection, organization_id: str) -> None:
        self._connection = connection
        self._organization_id = organization_id

    def list_all(self, project_id: str) -> Sequence[Decision]:
        """Return every decision of a project, newest first."""
        query = (
            select(decisions_table)
            .where(decisions_table.c.organization_id == self._organization_id)
            .where(decisions_table.c.project_id == project_id)
            .order_by(decisions_table.c.decided_on.desc(), decisions_table.c.id.desc())
        )
        rows = self._connection.execute(query).all()
        replacements = self._replacements_of([row.id for row in rows])
        return [_to_decision(row, replacements.get(row.id)) for row in rows]

    def find(self, decision_id: str, *, lock: bool = False) -> Decision | None:
        """Return one decision, or None if missing in this organization."""
        query: Select[tuple[Any, ...]] = (
            select(decisions_table)
            .where(decisions_table.c.organization_id == self._organization_id)
            .where(decisions_table.c.id == decision_id)
        )
        row = self._connection.execute(query.with_for_update() if lock else query).first()
        if not row:
            return None
        replacements = self._replacements_of([row.id])
        return _to_decision(row, replacements.get(row.id))

    def add(self, decision: Decision) -> bool:
        """Save a new decision. Returns False if it tries to replace an already-replaced one."""
        statement = insert_or_skip(decisions_table).values(
            id=decision.id,
            organization_id=self._organization_id,
            project_id=decision.project_id,
            question_id=decision.question_id,
            text=decision.text,
            reason=decision.reason,
            refused=[{"option": item.option, "why": item.why} for item in decision.refused],
            decided_by=decision.decided_by,
            decided_on=decision.decided_on,
            replaces=decision.replaces,
        )
        if decision.replaces is not None:
            statement = statement.on_conflict_do_nothing(
                index_elements=["replaces"],
                index_where=decisions_table.c.replaces.is_not(None),
            )
        return self._connection.scalar(statement.returning(decisions_table.c.id)) is not None

    def _replacements_of(self, decision_ids: Sequence[str]) -> dict[str, str]:
        if not decision_ids:
            return {}
        rows = self._connection.execute(
            select(decisions_table.c.replaces, decisions_table.c.id)
            .where(decisions_table.c.organization_id == self._organization_id)
            .where(is_one_of(decisions_table.c.replaces, decision_ids))
        )
        return {row.replaces: row.id for row in rows}


def _to_decision(row: Row[tuple[Any, ...]], replaced_by: str | None) -> Decision:
    refused = tuple(RefusedOption(option=item["option"], why=item["why"]) for item in row.refused)
    return Decision(
        id=row.id,
        project_id=row.project_id,
        question_id=row.question_id,
        text=row.text,
        reason=row.reason,
        refused=refused,
        decided_by=row.decided_by,
        decided_on=row.decided_on,
        replaces=row.replaces,
        replaced_by=replaced_by,
    )

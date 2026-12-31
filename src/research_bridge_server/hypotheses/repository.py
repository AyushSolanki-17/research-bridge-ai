"""Reads and writes hypotheses."""

from collections.abc import Sequence
from datetime import datetime
from typing import Any

from sqlalchemy import Connection, Row, Select, insert, select, update

from research_bridge_server.database.tables.hypotheses import hypotheses_table
from research_bridge_server.hypotheses.models import Hypothesis, HypothesisState


class HypothesisRepository:
    """Hypotheses of one organization."""

    def __init__(self, connection: Connection, organization_id: str) -> None:
        self._connection = connection
        self._organization_id = organization_id

    def list_all(self, project_id: str) -> Sequence[Hypothesis]:
        """Return every hypothesis of a project, newest first."""
        query = (
            select(hypotheses_table)
            .where(hypotheses_table.c.organization_id == self._organization_id)
            .where(hypotheses_table.c.project_id == project_id)
            .order_by(hypotheses_table.c.created_at.desc(), hypotheses_table.c.id.desc())
        )
        return [_to_hypothesis(row) for row in self._connection.execute(query)]

    def find(self, hypothesis_id: str, *, lock: bool = False) -> Hypothesis | None:
        """Return one hypothesis, or None if missing in this organization."""
        query: Select[tuple[Any, ...]] = (
            select(hypotheses_table)
            .where(hypotheses_table.c.organization_id == self._organization_id)
            .where(hypotheses_table.c.id == hypothesis_id)
        )
        row = self._connection.execute(query.with_for_update() if lock else query).first()
        return _to_hypothesis(row) if row else None

    def add(self, hypothesis: Hypothesis, created_by: str, created_at: datetime) -> None:
        """Save a new hypothesis."""
        self._connection.execute(
            insert(hypotheses_table).values(
                id=hypothesis.id,
                organization_id=self._organization_id,
                project_id=hypothesis.project_id,
                question_id=hypothesis.question_id,
                text=hypothesis.text,
                state=hypothesis.state,
                version=hypothesis.version,
                created_at=created_at,
                created_by=created_by,
            )
        )

    def save(self, hypothesis: Hypothesis, expected_version: int) -> bool:
        """Write a changed hypothesis. Returns False if the version is old."""
        result = self._connection.execute(
            update(hypotheses_table)
            .where(hypotheses_table.c.organization_id == self._organization_id)
            .where(hypotheses_table.c.id == hypothesis.id)
            .where(hypotheses_table.c.version == expected_version)
            .values(
                text=hypothesis.text,
                state=hypothesis.state,
                version=hypothesis.version,
            )
        )
        return result.rowcount == 1


def _to_hypothesis(row: Row[tuple[Any, ...]]) -> Hypothesis:
    return Hypothesis(
        id=row.id,
        project_id=row.project_id,
        question_id=row.question_id,
        text=row.text,
        state=HypothesisState(row.state),
        version=row.version,
    )

"""Reads and writes the private answers of runs."""

from collections.abc import Sequence
from datetime import datetime
from typing import Any
from uuid import uuid4

from sqlalchemy import ColumnElement, Connection, Row, delete, func, insert, select, update

from research_bridge_server.database.tables.runs import run_answers_table
from research_bridge_server.run_scoring.models import AnswerCounts, AnswerFilter, NewAnswer
from research_bridge_server.run_scoring.scores import AnswerItem

_answers = run_answers_table.c
_FILTERS: dict[AnswerFilter, ColumnElement[bool]] = {
    AnswerFilter.REPEATED: _answers.is_repeated.is_(True),
    AnswerFilter.WRONG: _answers.is_right.is_(False) & _answers.is_repeated.is_(False),
    AnswerFilter.MISSING: _answers.is_missing.is_(True),
}


class AnswerRepository:
    """Answers of one organization's runs."""

    def __init__(self, connection: Connection, organization_id: str) -> None:
        self._connection = connection
        self._organization_id = organization_id

    def add_all(
        self, project_id: str, run_id: str, answers: Sequence[NewAnswer], at: datetime
    ) -> None:
        """Save answers after those that the run already has, in this order."""
        if not answers:
            return
        last = self._connection.scalar(
            select(func.coalesce(func.max(_answers.sequence), 0)).where(self._of(run_id))
        )
        self._connection.execute(
            insert(run_answers_table),
            [
                {
                    "id": str(uuid4()),
                    "organization_id": self._organization_id,
                    "project_id": project_id,
                    "run_id": run_id,
                    "document_id": answer.document_id,
                    "sequence": sequence,
                    "predicted": answer.predicted,
                    "expected": answer.expected,
                    "is_right": answer.is_right,
                    "is_repeated": False,
                    "is_missing": answer.is_missing,
                    "created_at": at,
                }
                for sequence, answer in enumerate(answers, int(last or 0) + 1)
            ],
        )

    def has_any(self, run_id: str) -> bool:
        """Whether the run sent answers."""
        found = select(_answers.id).where(self._of(run_id)).limit(1)
        return self._connection.scalar(found) is not None

    def mark_repeated(self, run_id: str) -> None:
        """Mark every answer that a later one for the same document replaced."""
        place = func.row_number().over(
            partition_by=_answers.document_id, order_by=_answers.sequence.desc()
        )
        ranked = (
            select(_answers.id, place.label("place"))
            .where(
                self._of(run_id), _answers.is_missing.is_(False), _answers.is_repeated.is_(False)
            )
            .subquery()
        )
        self._connection.execute(
            update(run_answers_table)
            .where(_answers.organization_id == self._organization_id)
            .where(_answers.id == ranked.c.id, ranked.c.place > 1)
            .values(is_repeated=True)
        )

    def count(self, run_id: str) -> AnswerCounts:
        """Count the run's answers. Mark the repeated ones first."""
        missing, repeated = _answers.is_missing, _answers.is_repeated
        row = self._connection.execute(
            select(
                func.count().filter(~missing).label("answers"),
                func.count().filter(~missing, ~repeated).label("documents"),
                func.count().filter(~missing, repeated).label("repeated"),
                func.count().filter(missing).label("missing"),
            ).where(self._of(run_id))
        ).one()
        return AnswerCounts(row.answers, row.documents, row.repeated, row.missing)

    def list_last(self, run_id: str) -> list[AnswerItem]:
        """Return the last answer for each document. Mark the repeated ones first."""
        rows = self._connection.execute(
            select(_answers.predicted, _answers.expected, _answers.is_right).where(
                self._of(run_id), _answers.is_missing.is_(False), _answers.is_repeated.is_(False)
            )
        )
        return [AnswerItem(row.predicted, row.expected, row.is_right) for row in rows]

    def list_all(
        self, run_id: str, only: AnswerFilter | None = None
    ) -> Sequence[Row[tuple[Any, ...]]]:
        """Return the answers in the order they were sent."""
        query = select(run_answers_table).where(self._of(run_id))
        if only is not None:
            query = query.where(_FILTERS[only])
        return self._connection.execute(query.order_by(_answers.sequence.asc())).all()

    def delete_all(self, run_id: str) -> None:
        """Delete the run's answers."""
        self._connection.execute(delete(run_answers_table).where(self._of(run_id)))

    def _of(self, run_id: str) -> ColumnElement[bool]:
        return (_answers.organization_id == self._organization_id) & (_answers.run_id == run_id)

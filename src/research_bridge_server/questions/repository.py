"""Reads and writes research questions."""

from collections.abc import Sequence
from datetime import datetime
from typing import Any

from sqlalchemy import Connection, Row, Select, insert, select, update

from research_bridge_server.database.tables.questions import questions_table
from research_bridge_server.questions.models import Question, QuestionState


class QuestionRepository:
    """Research questions of one organization."""

    def __init__(self, connection: Connection, organization_id: str) -> None:
        self._connection = connection
        self._organization_id = organization_id

    def list_all(self, project_id: str) -> Sequence[Question]:
        """Return every research question of a project, newest first."""
        query = (
            select(questions_table)
            .where(questions_table.c.organization_id == self._organization_id)
            .where(questions_table.c.project_id == project_id)
            .order_by(questions_table.c.created_at.desc(), questions_table.c.id.desc())
        )
        return [_to_question(row) for row in self._connection.execute(query)]

    def find(self, question_id: str, *, lock: bool = False) -> Question | None:
        """Return one research question, or None if missing in this organization."""
        query: Select[tuple[Any, ...]] = (
            select(questions_table)
            .where(questions_table.c.organization_id == self._organization_id)
            .where(questions_table.c.id == question_id)
        )
        row = self._connection.execute(query.with_for_update() if lock else query).first()
        return _to_question(row) if row else None

    def add(self, question: Question, created_by: str, created_at: datetime) -> None:
        """Save a new research question."""
        self._connection.execute(
            insert(questions_table).values(
                id=question.id,
                organization_id=self._organization_id,
                project_id=question.project_id,
                text=question.text,
                state=question.state,
                scope=question.scope,
                field=question.field,
                expected_output=question.expected_output,
                assumptions=question.assumptions,
                answer=question.answer,
                answer_behind=list(question.answer_behind),
                dropped_because=question.dropped_because,
                version=question.version,
                created_at=created_at,
                created_by=created_by,
            )
        )

    def save(self, question: Question, expected_version: int) -> bool:
        """Write a changed research question. Returns False if the version is old."""
        result = self._connection.execute(
            update(questions_table)
            .where(questions_table.c.organization_id == self._organization_id)
            .where(questions_table.c.id == question.id)
            .where(questions_table.c.version == expected_version)
            .values(
                text=question.text,
                state=question.state,
                scope=question.scope,
                field=question.field,
                expected_output=question.expected_output,
                assumptions=question.assumptions,
                answer=question.answer,
                answer_behind=list(question.answer_behind),
                dropped_because=question.dropped_because,
                version=question.version,
            )
        )
        return result.rowcount == 1


def _to_question(row: Row[tuple[Any, ...]]) -> Question:
    return Question(
        id=row.id,
        project_id=row.project_id,
        text=row.text,
        state=QuestionState(row.state),
        scope=row.scope,
        field=row.field,
        expected_output=row.expected_output,
        assumptions=row.assumptions,
        answer=row.answer,
        answer_behind=tuple(row.answer_behind or ()),
        dropped_because=row.dropped_because,
        version=row.version,
    )

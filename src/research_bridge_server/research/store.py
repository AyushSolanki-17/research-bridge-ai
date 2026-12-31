"""Reads and writes research questions, hypotheses and decisions."""

from collections.abc import Sequence
from datetime import datetime
from typing import Any

from sqlalchemy import (
    Column,
    Connection,
    DateTime,
    Integer,
    MetaData,
    Row,
    Select,
    Table,
    Text,
    insert,
    select,
    update,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import insert as insert_or_skip

from research_bridge_server.research.models import (
    Decision,
    Hypothesis,
    HypothesisState,
    Question,
    QuestionState,
    RefusedOption,
)

_metadata = MetaData()

# The migrations own the full definition. This names only what the queries use.
_questions = Table(
    "questions",
    _metadata,
    Column("id", Text),
    Column("organization_id", Text),
    Column("project_id", Text),
    Column("text", Text),
    Column("state", Text),
    Column("scope", Text),
    Column("field", Text),
    Column("expected_output", Text),
    Column("assumptions", Text),
    Column("answer", Text),
    Column("dropped_because", Text),
    Column("version", Integer),
    Column("created_at", DateTime(timezone=True)),
    Column("created_by", Text),
)

_hypotheses = Table(
    "hypotheses",
    _metadata,
    Column("id", Text),
    Column("organization_id", Text),
    Column("project_id", Text),
    Column("question_id", Text),
    Column("text", Text),
    Column("state", Text),
    Column("version", Integer),
    Column("created_at", DateTime(timezone=True)),
    Column("created_by", Text),
)

_decisions = Table(
    "decisions",
    _metadata,
    Column("id", Text),
    Column("organization_id", Text),
    Column("project_id", Text),
    Column("question_id", Text),
    Column("text", Text),
    Column("reason", Text),
    Column("refused", JSONB),
    Column("decided_by", Text),
    Column("decided_on", DateTime(timezone=True)),
    Column("replaces", Text),
)


class ResearchStore:
    """Repository of research records. It sees only the records of one organization."""

    def __init__(self, connection: Connection, organization_id: str) -> None:
        self._connection = connection
        self._organization_id = organization_id

    def list_questions(self, project_id: str) -> Sequence[Question]:
        """Return every research question of a project, newest first."""
        query = (
            select(_questions)
            .where(_questions.c.organization_id == self._organization_id)
            .where(_questions.c.project_id == project_id)
            .order_by(_questions.c.created_at.desc(), _questions.c.id.desc())
        )
        return [_to_question(row) for row in self._connection.execute(query)]

    def find_question(self, question_id: str, *, lock: bool = False) -> Question | None:
        """Return one research question, or None if missing in this organization."""
        query: Select[tuple[Any, ...]] = (
            select(_questions)
            .where(_questions.c.organization_id == self._organization_id)
            .where(_questions.c.id == question_id)
        )
        row = self._connection.execute(query.with_for_update() if lock else query).first()
        return _to_question(row) if row else None

    def add_question(self, question: Question, created_by: str, created_at: datetime) -> None:
        """Save a new research question."""
        self._connection.execute(
            insert(_questions).values(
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
                dropped_because=question.dropped_because,
                version=question.version,
                created_at=created_at,
                created_by=created_by,
            )
        )

    def save_question(self, question: Question, expected_version: int) -> bool:
        """Write a changed research question. Returns False if the version is old."""
        result = self._connection.execute(
            update(_questions)
            .where(_questions.c.organization_id == self._organization_id)
            .where(_questions.c.id == question.id)
            .where(_questions.c.version == expected_version)
            .values(
                text=question.text,
                state=question.state,
                scope=question.scope,
                field=question.field,
                expected_output=question.expected_output,
                assumptions=question.assumptions,
                answer=question.answer,
                dropped_because=question.dropped_because,
                version=question.version,
            )
        )
        return result.rowcount == 1

    def list_hypotheses(self, project_id: str) -> Sequence[Hypothesis]:
        """Return every hypothesis of a project, newest first."""
        query = (
            select(_hypotheses)
            .where(_hypotheses.c.organization_id == self._organization_id)
            .where(_hypotheses.c.project_id == project_id)
            .order_by(_hypotheses.c.created_at.desc(), _hypotheses.c.id.desc())
        )
        return [_to_hypothesis(row) for row in self._connection.execute(query)]

    def find_hypothesis(self, hypothesis_id: str, *, lock: bool = False) -> Hypothesis | None:
        """Return one hypothesis, or None if missing in this organization."""
        query: Select[tuple[Any, ...]] = (
            select(_hypotheses)
            .where(_hypotheses.c.organization_id == self._organization_id)
            .where(_hypotheses.c.id == hypothesis_id)
        )
        row = self._connection.execute(query.with_for_update() if lock else query).first()
        return _to_hypothesis(row) if row else None

    def add_hypothesis(self, hypothesis: Hypothesis, created_by: str, created_at: datetime) -> None:
        """Save a new hypothesis."""
        self._connection.execute(
            insert(_hypotheses).values(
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

    def save_hypothesis(self, hypothesis: Hypothesis, expected_version: int) -> bool:
        """Write a changed hypothesis. Returns False if the version is old."""
        result = self._connection.execute(
            update(_hypotheses)
            .where(_hypotheses.c.organization_id == self._organization_id)
            .where(_hypotheses.c.id == hypothesis.id)
            .where(_hypotheses.c.version == expected_version)
            .values(
                text=hypothesis.text,
                state=hypothesis.state,
                version=hypothesis.version,
            )
        )
        return result.rowcount == 1

    def list_decisions(self, project_id: str) -> Sequence[Decision]:
        """Return every decision of a project, newest first."""
        query = (
            select(_decisions)
            .where(_decisions.c.organization_id == self._organization_id)
            .where(_decisions.c.project_id == project_id)
            .order_by(_decisions.c.decided_on.desc(), _decisions.c.id.desc())
        )
        rows = self._connection.execute(query).all()
        replacements = self._replacements_of([row.id for row in rows])
        return [_to_decision(row, replacements.get(row.id)) for row in rows]

    def find_decision(self, decision_id: str, *, lock: bool = False) -> Decision | None:
        """Return one decision, or None if missing in this organization."""
        query: Select[tuple[Any, ...]] = (
            select(_decisions)
            .where(_decisions.c.organization_id == self._organization_id)
            .where(_decisions.c.id == decision_id)
        )
        row = self._connection.execute(query.with_for_update() if lock else query).first()
        if not row:
            return None
        replacements = self._replacements_of([row.id])
        return _to_decision(row, replacements.get(row.id))

    def add_decision(self, decision: Decision) -> bool:
        """Save a new decision. Returns False if it tries to replace an already-replaced one."""
        statement = insert_or_skip(_decisions).values(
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
                index_where=_decisions.c.replaces.is_not(None),
            )
        return self._connection.scalar(statement.returning(_decisions.c.id)) is not None

    def _replacements_of(self, decision_ids: Sequence[str]) -> dict[str, str]:
        if not decision_ids:
            return {}
        rows = self._connection.execute(
            select(_decisions.c.replaces, _decisions.c.id)
            .where(_decisions.c.organization_id == self._organization_id)
            .where(_decisions.c.replaces.in_(decision_ids))
        )
        return {row.replaces: row.id for row in rows}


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
        dropped_because=row.dropped_because,
        version=row.version,
    )


def _to_hypothesis(row: Row[tuple[Any, ...]]) -> Hypothesis:
    return Hypothesis(
        id=row.id,
        project_id=row.project_id,
        question_id=row.question_id,
        text=row.text,
        state=HypothesisState(row.state),
        version=row.version,
    )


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

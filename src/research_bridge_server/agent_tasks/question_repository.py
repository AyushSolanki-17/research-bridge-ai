"""Reads and writes the questions of one organization."""

from collections.abc import Sequence
from datetime import datetime

from sqlalchemy import Connection, and_, insert, select, update
from sqlalchemy.engine import RowMapping

from research_bridge_server.agent_tasks.models import (
    AgentQuestion,
    AttemptStatus,
    OpenQuestionNotice,
    TaskState,
)
from research_bridge_server.database.tables.agent_tasks import (
    agent_attempts_table,
    agent_questions_table,
    agent_tasks_table,
)
from research_bridge_server.database.tables.tickets import tickets_table

# A question stays open only while the attempt that asked it is still wanted.
_OPEN_NOTICES = (
    select(
        agent_questions_table.c.id,
        agent_questions_table.c.task_id,
        agent_questions_table.c.project_id,
        agent_questions_table.c.question,
        agent_questions_table.c.created_at,
        tickets_table.c.id.label("ticket_id"),
        tickets_table.c.number.label("ticket_number"),
        tickets_table.c.title.label("ticket_title"),
    )
    .join(agent_tasks_table, agent_tasks_table.c.id == agent_questions_table.c.task_id)
    .join(tickets_table, tickets_table.c.id == agent_tasks_table.c.ticket_id)
    .join(
        agent_attempts_table,
        and_(
            agent_attempts_table.c.task_id == agent_questions_table.c.task_id,
            agent_attempts_table.c.started_at <= agent_questions_table.c.created_at,
            agent_attempts_table.c.status.in_(
                [AttemptStatus.ACTIVE.value, AttemptStatus.REPORTED.value]
            ),
        ),
    )
    .where(
        agent_questions_table.c.answered_at.is_(None),
        agent_tasks_table.c.state.in_(
            [
                TaskState.TAKEN.value,
                TaskState.ASKING.value,
                TaskState.IN_REVIEW.value,
            ]
        ),
    )
)


class QuestionRepository:
    """Reads and writes the questions of one organization."""

    def __init__(self, connection: Connection, organization_id: str) -> None:
        self._conn = connection
        self._org = organization_id

    def add(self, question: AgentQuestion) -> None:
        """Insert a new question from an agent."""
        self._conn.execute(
            insert(agent_questions_table).values(
                id=question.id,
                organization_id=self._org,
                project_id=question.project_id,
                task_id=question.task_id,
                question=question.question,
                answer=question.answer,
                answered_by=question.answered_by,
                answered_at=question.answered_at,
                seen_by_agent_at=question.seen_by_agent_at,
                created_at=question.created_at,
            )
        )

    def find(self, question_id: str) -> AgentQuestion | None:
        """Find a question by ID within this organization."""
        row = (
            self._conn.execute(
                select(agent_questions_table).where(
                    agent_questions_table.c.organization_id == self._org,
                    agent_questions_table.c.id == question_id,
                )
            )
            .mappings()
            .first()
        )
        return _to_question(row) if row else None

    def list_for_tasks(self, task_ids: Sequence[str]) -> list[AgentQuestion]:
        """List the questions of these tasks, oldest first."""
        rows = (
            self._conn.execute(
                select(agent_questions_table)
                .where(
                    agent_questions_table.c.organization_id == self._org,
                    agent_questions_table.c.task_id.in_(task_ids),
                )
                .order_by(agent_questions_table.c.created_at.asc())
            )
            .mappings()
            .all()
        )
        return [_to_question(row) for row in rows]

    def answer(self, question_id: str, answer: str, answered_by: str, now: datetime) -> bool:
        """Save a person's answer. Returns False if it was answered before."""
        result = self._conn.execute(
            update(agent_questions_table)
            .where(
                agent_questions_table.c.organization_id == self._org,
                agent_questions_table.c.id == question_id,
                agent_questions_table.c.answered_at.is_(None),
            )
            .values(answer=answer, answered_by=answered_by, answered_at=now)
        )
        return bool(result.rowcount)

    def mark_answers_seen(self, task_id: str, now: datetime) -> list[AgentQuestion]:
        """Return answered questions the agent has not seen yet and mark them seen."""
        rows = (
            self._conn.execute(
                select(agent_questions_table)
                .where(
                    agent_questions_table.c.organization_id == self._org,
                    agent_questions_table.c.task_id == task_id,
                    agent_questions_table.c.answer.is_not(None),
                    agent_questions_table.c.seen_by_agent_at.is_(None),
                )
                .order_by(agent_questions_table.c.answered_at.asc())
            )
            .mappings()
            .all()
        )
        if rows:
            ids = [str(row["id"]) for row in rows]
            self._conn.execute(
                update(agent_questions_table)
                .where(
                    agent_questions_table.c.organization_id == self._org,
                    agent_questions_table.c.id.in_(ids),
                )
                .values(seen_by_agent_at=now)
            )
        return [_to_question(row) for row in rows]

    def list_open(self) -> list[OpenQuestionNotice]:
        """Return unanswered agent questions across this organization, oldest first."""
        rows = (
            self._conn.execute(
                _OPEN_NOTICES.where(agent_questions_table.c.organization_id == self._org).order_by(
                    agent_questions_table.c.created_at.asc()
                )
            )
            .mappings()
            .all()
        )
        return [
            OpenQuestionNotice(
                id=str(row["id"]),
                task_id=str(row["task_id"]),
                project_id=str(row["project_id"]),
                ticket_id=str(row["ticket_id"]),
                ticket_number=int(row["ticket_number"]),
                ticket_title=str(row["ticket_title"]),
                question=str(row["question"]),
                asked_at=row["created_at"],
            )
            for row in rows
        ]


def _to_question(row: RowMapping) -> AgentQuestion:
    return AgentQuestion(
        id=str(row["id"]),
        task_id=str(row["task_id"]),
        project_id=str(row["project_id"]),
        question=str(row["question"]),
        answer=str(row["answer"]) if row["answer"] is not None else None,
        answered_by=str(row["answered_by"]) if row["answered_by"] is not None else None,
        answered_at=row["answered_at"],
        seen_by_agent_at=row["seen_by_agent_at"],
        created_at=row["created_at"],
    )

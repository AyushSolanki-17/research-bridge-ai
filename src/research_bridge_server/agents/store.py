"""SQLAlchemy Core storage for agent connections, tasks, attempts, and questions."""

from collections.abc import Sequence
from datetime import datetime
from typing import Any

from sqlalchemy import (
    Boolean,
    Column,
    Connection,
    DateTime,
    Integer,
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

from research_bridge_server.agents.models import (
    ATTEMPT_SOURCE,
    AgentActivity,
    AgentAttempt,
    AgentConnection,
    AgentQuestion,
    AgentTaskRow,
    AttemptStatus,
    CheckResult,
    OpenQuestionNotice,
    ReportedCheck,
    TaskState,
    WorkReport,
)

_METADATA = MetaData()

CONNECTIONS = Table(
    "agent_connections",
    _METADATA,
    Column("id", Text, primary_key=True),
    Column("organization_id", Text, nullable=False),
    Column("name", Text, nullable=False),
    Column("token_hash", Text, nullable=False),
    Column("project_ids", JSONB, nullable=False),
    Column("expires_at", DateTime(timezone=True), nullable=False),
    Column("revoked_at", DateTime(timezone=True)),
    Column("last_seen_at", DateTime(timezone=True)),
    Column("created_by", Text, nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
)

TASKS = Table(
    "agent_tasks",
    _METADATA,
    Column("id", Text, primary_key=True),
    Column("organization_id", Text, nullable=False),
    Column("project_id", Text, nullable=False),
    Column("ticket_id", Text, nullable=False),
    Column("state", Text, nullable=False),
    Column("repository", Text, nullable=False),
    Column("branch", Text, nullable=False),
    Column("for_agent", Text),
    Column("attachments", JSONB, nullable=False),
    Column("limits", JSONB, nullable=False),
    Column("agent_name", Text),
    Column("agent_model", Text),
    Column("agent_computer", Text),
    Column("connection_id", Text),
    Column("last_word", Text, nullable=False),
    Column("last_seen_at", DateTime(timezone=True)),
    Column("version", Integer, nullable=False),
    Column("created_by", Text, nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("changed_files", JSONB, nullable=False),
    Column("file_warnings", JSONB, nullable=False),
)

ATTEMPTS = Table(
    "agent_attempts",
    _METADATA,
    Column("id", Text, primary_key=True),
    Column("organization_id", Text, nullable=False),
    Column("project_id", Text, nullable=False),
    Column("task_id", Text, nullable=False),
    Column("connection_id", Text),
    Column("agent_name", Text, nullable=False),
    Column("agent_model", Text, nullable=False),
    Column("agent_computer", Text, nullable=False),
    Column("branch", Text, nullable=False),
    Column("started_at", DateTime(timezone=True), nullable=False),
    Column("ended_at", DateTime(timezone=True)),
    Column("summary", Text, nullable=False),
    Column("status", Text, nullable=False),
    Column("commits", JSONB, nullable=False),
    Column("checks", JSONB, nullable=False),
    Column("no_checks_reason", Text, nullable=False),
    Column("problems", Text, nullable=False),
    Column("not_done", JSONB, nullable=False),
    Column("runs", JSONB, nullable=False),
    Column("artifacts", JSONB, nullable=False),
    Column("pull_requests", JSONB, nullable=False),
    Column("source", Text, nullable=False),
)

ACTIVITY = Table(
    "agent_activity",
    _METADATA,
    Column("id", Text, primary_key=True),
    Column("organization_id", Text, nullable=False),
    Column("project_id", Text, nullable=False),
    Column("task_id", Text, nullable=False),
    Column("attempt_id", Text),
    Column("kind", Text, nullable=False),
    Column("agent_name", Text, nullable=False),
    Column("agent_model", Text, nullable=False),
    Column("text", Text, nullable=False),
    Column("at", DateTime(timezone=True), nullable=False),
)

QUESTIONS = Table(
    "agent_questions",
    _METADATA,
    Column("id", Text, primary_key=True),
    Column("organization_id", Text, nullable=False),
    Column("project_id", Text, nullable=False),
    Column("task_id", Text, nullable=False),
    Column("question", Text, nullable=False),
    Column("answer", Text),
    Column("answered_by", Text),
    Column("answered_at", DateTime(timezone=True)),
    Column("seen_by_agent_at", DateTime(timezone=True)),
    Column("created_at", DateTime(timezone=True), nullable=False),
)

_TICKETS = Table(
    "tickets",
    _METADATA,
    Column("id", Text, primary_key=True),
    Column("organization_id", Text, nullable=False),
    Column("project_id", Text, nullable=False),
    Column("number", Integer, nullable=False),
    Column("title", Text, nullable=False),
    Column("state", Text, nullable=False),
    Column("priority", Text, nullable=False),
    Column("description", Text, nullable=False),
    Column("reason", Text, nullable=False),
    Column("checks", JSONB, nullable=False),
    Column("deleted", Boolean, nullable=True),
)


class AgentStore:
    """Database access for one organization's agent queue."""

    def __init__(self, connection: Connection, organization_id: str) -> None:
        self._conn = connection
        self._org = organization_id

    def add_connection(self, item: AgentConnection, token_hash: str) -> None:
        """Save a new agent connection."""
        self._conn.execute(
            insert(CONNECTIONS).values(
                id=item.id,
                organization_id=self._org,
                name=item.name,
                token_hash=token_hash,
                project_ids=list(item.project_ids),
                expires_at=item.expires_at,
                revoked_at=item.revoked_at,
                last_seen_at=item.last_seen_at,
                created_by=item.created_by,
                created_at=item.created_at,
            )
        )

    def list_connections(self) -> list[AgentConnection]:
        """List all connections for this organization, newest first."""
        rows = (
            self._conn.execute(
                select(CONNECTIONS)
                .where(CONNECTIONS.c.organization_id == self._org)
                .order_by(CONNECTIONS.c.created_at.desc())
            )
            .mappings()
            .all()
        )
        return [_to_connection(row) for row in rows]

    def find_connection(self, connection_id: str) -> AgentConnection | None:
        """Find one connection by ID within this organization."""
        row = (
            self._conn.execute(
                select(CONNECTIONS).where(
                    CONNECTIONS.c.organization_id == self._org,
                    CONNECTIONS.c.id == connection_id,
                )
            )
            .mappings()
            .first()
        )
        return _to_connection(row) if row else None

    def revoke_connection(self, connection_id: str, now: datetime) -> bool:
        """Mark a connection as revoked. Returns whether a row was updated."""
        result = self._conn.execute(
            update(CONNECTIONS)
            .where(
                CONNECTIONS.c.organization_id == self._org,
                CONNECTIONS.c.id == connection_id,
                CONNECTIONS.c.revoked_at.is_(None),
            )
            .values(revoked_at=now)
        )
        return bool(result.rowcount)

    def touch_connection(self, connection_id: str, now: datetime) -> None:
        """Record when a connection was last used."""
        self._conn.execute(
            update(CONNECTIONS).where(CONNECTIONS.c.id == connection_id).values(last_seen_at=now)
        )

    def add_task(self, task: AgentTaskRow) -> None:
        """Insert a queued task."""
        self._conn.execute(
            insert(TASKS).values(
                id=task.id,
                organization_id=self._org,
                project_id=task.project_id,
                ticket_id=task.ticket_id,
                state=task.state.value,
                repository=task.repository,
                branch=task.branch,
                for_agent=task.for_agent,
                attachments=list(task.attachments),
                limits=task.limits,
                agent_name=task.agent_name,
                agent_model=task.agent_model,
                agent_computer=task.agent_computer,
                connection_id=task.connection_id,
                last_word=task.last_word,
                last_seen_at=task.last_seen_at,
                version=task.version,
                created_by=task.created_by,
                created_at=task.created_at,
                changed_files=list(task.changed_files),
                file_warnings=list(task.file_warnings),
            )
        )

    def find_task(self, task_id: str, *, for_update: bool = False) -> AgentTaskRow | None:
        """Find one task by ID within this organization, optionally locking its row."""
        query = select(TASKS).where(TASKS.c.organization_id == self._org, TASKS.c.id == task_id)
        if for_update:
            query = query.with_for_update()
        row = self._conn.execute(query).mappings().first()
        return _to_task(row) if row else None

    def list_tasks(
        self,
        *,
        project_ids: Sequence[str] | None = None,
        state: TaskState | None = None,
    ) -> list[AgentTaskRow]:
        """List tasks in this organization with optional project and state filters."""
        conditions: list[Any] = [TASKS.c.organization_id == self._org]
        if project_ids is not None:
            conditions.append(TASKS.c.project_id.in_(list(project_ids)))
        if state is not None:
            conditions.append(TASKS.c.state == state.value)
        rows = (
            self._conn.execute(
                select(TASKS).where(and_(*conditions)).order_by(TASKS.c.created_at.asc())
            )
            .mappings()
            .all()
        )
        return [_to_task(row) for row in rows]

    def find_latest_task_for_ticket(self, ticket_id: str) -> AgentTaskRow | None:
        """Find the newest task for a ticket within this organization."""
        row = (
            self._conn.execute(
                select(TASKS)
                .where(
                    TASKS.c.organization_id == self._org,
                    TASKS.c.ticket_id == ticket_id,
                )
                .order_by(TASKS.c.created_at.desc())
            )
            .mappings()
            .first()
        )
        return _to_task(row) if row else None

    def update_latest_attempt_status(self, task_id: str, status: AttemptStatus) -> None:
        """Set what a person decided about the newest attempt, if it reached them."""
        latest = (
            self._conn.execute(
                select(ATTEMPTS.c.id, ATTEMPTS.c.status)
                .where(ATTEMPTS.c.organization_id == self._org, ATTEMPTS.c.task_id == task_id)
                .order_by(ATTEMPTS.c.started_at.desc())
            )
            .mappings()
            .first()
        )
        reached = {AttemptStatus.ACTIVE.value, AttemptStatus.REPORTED.value}
        if latest is None or str(latest["status"]) not in reached:
            return
        self._conn.execute(
            update(ATTEMPTS)
            .where(ATTEMPTS.c.organization_id == self._org, ATTEMPTS.c.id == str(latest["id"]))
            .values(status=status.value)
        )

    def list_open_tasks_in_repository(self, task: AgentTaskRow) -> list[AgentTaskRow]:
        """List the other unfinished tasks in the same repository as this one.

        Tasks without a named repository are compared within their project.
        """
        conditions: list[Any] = [
            TASKS.c.organization_id == self._org,
            TASKS.c.repository == task.repository,
            TASKS.c.id != task.id,
            TASKS.c.state.in_(
                [TaskState.TAKEN.value, TaskState.ASKING.value, TaskState.IN_REVIEW.value]
            ),
        ]
        if not task.repository:
            conditions.append(TASKS.c.project_id == task.project_id)
        rows = self._conn.execute(select(TASKS).where(and_(*conditions))).mappings().all()
        return [_to_task(row) for row in rows]

    def is_branch_in_use(self, repository: str, branch: str) -> bool:
        """Whether an unfinished task already has this branch in this repository."""
        row = self._conn.execute(
            select(TASKS.c.id).where(
                TASKS.c.organization_id == self._org,
                TASKS.c.repository == repository,
                TASKS.c.branch == branch,
                TASKS.c.state != TaskState.APPROVED.value,
            )
        ).first()
        return row is not None

    def revoke_connections_by(self, person_id: str, now: datetime) -> None:
        """Cancel every connection that one person made."""
        self._conn.execute(
            update(CONNECTIONS)
            .where(
                CONNECTIONS.c.organization_id == self._org,
                CONNECTIONS.c.created_by == person_id,
                CONNECTIONS.c.revoked_at.is_(None),
            )
            .values(revoked_at=now)
        )

    def has_open_task_for_ticket(self, ticket_id: str) -> bool:
        """Whether there is already a non-approved task for this ticket."""
        row = self._conn.execute(
            select(TASKS.c.id).where(
                TASKS.c.organization_id == self._org,
                TASKS.c.ticket_id == ticket_id,
                TASKS.c.state != TaskState.APPROVED.value,
            )
        ).first()
        return row is not None

    def update_task(self, task_id: str, **values: object) -> None:
        """Update columns on a task belonging to this organization and bump its version."""
        cleaned = {
            key: (val.value if isinstance(val, TaskState) else val) for key, val in values.items()
        }
        self._conn.execute(
            update(TASKS)
            .where(TASKS.c.organization_id == self._org, TASKS.c.id == task_id)
            .values(version=TASKS.c.version + 1, **cleaned)
        )

    def add_attempt(self, attempt: AgentAttempt) -> None:
        """Insert a new attempt row."""
        self._conn.execute(
            insert(ATTEMPTS).values(
                id=attempt.id,
                organization_id=self._org,
                project_id=attempt.project_id,
                task_id=attempt.task_id,
                connection_id=attempt.connection_id,
                agent_name=attempt.agent_name,
                agent_model=attempt.agent_model,
                agent_computer=attempt.agent_computer,
                branch=attempt.branch,
                started_at=attempt.started_at,
                ended_at=attempt.ended_at,
                summary=attempt.summary,
                status=attempt.status.value,
                commits=list(attempt.commits),
                checks=[
                    {"name": c.name, "result": c.result.value, "note": c.note}
                    for c in attempt.checks
                ],
                no_checks_reason=attempt.no_checks_reason,
                problems=attempt.problems,
                not_done=list(attempt.not_done),
                runs=list(attempt.runs),
                artifacts=list(attempt.artifacts),
                pull_requests=list(attempt.pull_requests),
                source=attempt.source,
            )
        )

    def find_active_attempt(self, task_id: str) -> AgentAttempt | None:
        """Find the currently active attempt for a task, if any."""
        row = (
            self._conn.execute(
                select(ATTEMPTS).where(
                    ATTEMPTS.c.organization_id == self._org,
                    ATTEMPTS.c.task_id == task_id,
                    ATTEMPTS.c.status == AttemptStatus.ACTIVE.value,
                )
            )
            .mappings()
            .first()
        )
        return _to_attempt(row) if row else None

    def append_runs_to_active_attempt(self, task_id: str, new_runs: Sequence[str]) -> None:
        """Attach run IDs reported during progress updates to the active attempt."""
        active = self.find_active_attempt(task_id)
        if active is None or not new_runs:
            return
        merged = list(dict.fromkeys([*active.runs, *new_runs]))
        self._conn.execute(
            update(ATTEMPTS)
            .where(ATTEMPTS.c.organization_id == self._org, ATTEMPTS.c.id == active.id)
            .values(runs=merged)
        )

    def append_commits_to_active_attempt(self, task_id: str, new_commits: Sequence[str]) -> None:
        """Attach commit hashes reported during progress so they stay if taken back."""
        active = self.find_active_attempt(task_id)
        if active is None or not new_commits:
            return
        merged = list(dict.fromkeys([*active.commits, *new_commits]))
        self._conn.execute(
            update(ATTEMPTS)
            .where(ATTEMPTS.c.organization_id == self._org, ATTEMPTS.c.id == active.id)
            .values(commits=merged)
        )

    def list_attempts_for_ticket(self, ticket_id: str) -> list[AgentAttempt]:
        """List every attempt across all tasks for one ticket, oldest first."""
        rows = (
            self._conn.execute(
                select(ATTEMPTS)
                .join(TASKS, TASKS.c.id == ATTEMPTS.c.task_id)
                .where(
                    ATTEMPTS.c.organization_id == self._org,
                    TASKS.c.ticket_id == ticket_id,
                )
                .order_by(ATTEMPTS.c.started_at.asc())
            )
            .mappings()
            .all()
        )
        return [_to_attempt(row) for row in rows]

    def close_active_attempt_with_report(
        self, task_id: str, report: WorkReport, now: datetime
    ) -> AgentAttempt | None:
        """Close the active attempt with a full structured work report."""
        active = self.find_active_attempt(task_id)
        if active is None:
            return None
        merged_runs = list(dict.fromkeys([*active.runs, *report.runs]))
        merged_commits = list(dict.fromkeys([*active.commits, *report.commits]))
        self._conn.execute(
            update(ATTEMPTS)
            .where(ATTEMPTS.c.organization_id == self._org, ATTEMPTS.c.id == active.id)
            .values(
                status=AttemptStatus.REPORTED.value,
                ended_at=now,
                summary=report.summary,
                commits=merged_commits,
                checks=[
                    {"name": c.name, "result": c.result.value, "note": c.note}
                    for c in report.checks
                ],
                no_checks_reason=report.no_checks_reason,
                problems=report.problems,
                not_done=list(report.not_done),
                runs=merged_runs,
                artifacts=list(report.artifacts),
                pull_requests=list(report.pull_requests),
                source=ATTEMPT_SOURCE,
            )
        )
        return active

    def add_activity(self, item: AgentActivity) -> None:
        """Record an agent activity line for a project."""
        self._conn.execute(
            insert(ACTIVITY).values(
                id=item.id,
                organization_id=self._org,
                project_id=item.project_id,
                task_id=item.task_id,
                attempt_id=item.attempt_id,
                kind=item.kind,
                agent_name=item.agent_name,
                agent_model=item.agent_model,
                text=item.text,
                at=item.at,
            )
        )

    def list_activity(self, project_id: str, after: datetime | None = None) -> list[AgentActivity]:
        """List agent activity for one project, optionally strictly after a timestamp."""
        conditions: list[Any] = [
            ACTIVITY.c.organization_id == self._org,
            ACTIVITY.c.project_id == project_id,
        ]
        if after is not None:
            conditions.append(ACTIVITY.c.at > after)
        rows = (
            self._conn.execute(
                select(ACTIVITY).where(and_(*conditions)).order_by(ACTIVITY.c.at.asc())
            )
            .mappings()
            .all()
        )
        return [
            AgentActivity(
                id=str(row["id"]),
                project_id=str(row["project_id"]),
                task_id=str(row["task_id"]),
                attempt_id=str(row["attempt_id"]) if row["attempt_id"] is not None else None,
                kind=str(row["kind"]),
                agent_name=str(row["agent_name"]),
                agent_model=str(row["agent_model"]),
                text=str(row["text"]),
                at=row["at"],
            )
            for row in rows
        ]

    def list_attempts(self, task_id: str) -> list[AgentAttempt]:
        """List attempts for a task, oldest first."""
        rows = (
            self._conn.execute(
                select(ATTEMPTS)
                .where(ATTEMPTS.c.organization_id == self._org, ATTEMPTS.c.task_id == task_id)
                .order_by(ATTEMPTS.c.started_at.asc())
            )
            .mappings()
            .all()
        )
        return [_to_attempt(row) for row in rows]

    def close_active_attempt(
        self, task_id: str, status: AttemptStatus, now: datetime, summary: str | None = None
    ) -> None:
        """Close the active attempt of a task."""
        values: dict[str, Any] = {"status": status.value, "ended_at": now}
        if summary is not None:
            values["summary"] = summary
        self._conn.execute(
            update(ATTEMPTS)
            .where(
                ATTEMPTS.c.organization_id == self._org,
                ATTEMPTS.c.task_id == task_id,
                ATTEMPTS.c.status == AttemptStatus.ACTIVE.value,
            )
            .values(**values)
        )

    def add_question(self, question: AgentQuestion) -> None:
        """Insert a new question from an agent."""
        self._conn.execute(
            insert(QUESTIONS).values(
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

    def find_question(self, question_id: str) -> AgentQuestion | None:
        """Find a question by ID within this organization."""
        row = (
            self._conn.execute(
                select(QUESTIONS).where(
                    QUESTIONS.c.organization_id == self._org,
                    QUESTIONS.c.id == question_id,
                )
            )
            .mappings()
            .first()
        )
        return _to_question(row) if row else None

    def list_questions(self, task_id: str) -> list[AgentQuestion]:
        """List questions for a task, oldest first."""
        rows = (
            self._conn.execute(
                select(QUESTIONS)
                .where(QUESTIONS.c.organization_id == self._org, QUESTIONS.c.task_id == task_id)
                .order_by(QUESTIONS.c.created_at.asc())
            )
            .mappings()
            .all()
        )
        return [_to_question(row) for row in rows]

    def answer_question(
        self, question_id: str, answer: str, answered_by: str, now: datetime
    ) -> bool:
        """Save a person's answer. Returns False if it was answered before."""
        result = self._conn.execute(
            update(QUESTIONS)
            .where(
                QUESTIONS.c.organization_id == self._org,
                QUESTIONS.c.id == question_id,
                QUESTIONS.c.answered_at.is_(None),
            )
            .values(answer=answer, answered_by=answered_by, answered_at=now)
        )
        return bool(result.rowcount)

    def mark_answers_seen(self, task_id: str, now: datetime) -> list[AgentQuestion]:
        """Return answered questions the agent has not seen yet and mark them seen."""
        rows = (
            self._conn.execute(
                select(QUESTIONS)
                .where(
                    QUESTIONS.c.organization_id == self._org,
                    QUESTIONS.c.task_id == task_id,
                    QUESTIONS.c.answer.is_not(None),
                    QUESTIONS.c.seen_by_agent_at.is_(None),
                )
                .order_by(QUESTIONS.c.answered_at.asc())
            )
            .mappings()
            .all()
        )
        if rows:
            ids = [str(row["id"]) for row in rows]
            self._conn.execute(
                update(QUESTIONS)
                .where(QUESTIONS.c.organization_id == self._org, QUESTIONS.c.id.in_(ids))
                .values(seen_by_agent_at=now)
            )
        return [_to_question(row) for row in rows]

    def list_open_question_notices(self) -> list[OpenQuestionNotice]:
        """Return unanswered agent questions across this organization, oldest first."""
        rows = (
            self._conn.execute(
                select(
                    QUESTIONS.c.id,
                    QUESTIONS.c.task_id,
                    QUESTIONS.c.project_id,
                    QUESTIONS.c.question,
                    QUESTIONS.c.created_at,
                    _TICKETS.c.id.label("ticket_id"),
                    _TICKETS.c.number.label("ticket_number"),
                    _TICKETS.c.title.label("ticket_title"),
                )
                .join(TASKS, TASKS.c.id == QUESTIONS.c.task_id)
                .join(_TICKETS, _TICKETS.c.id == TASKS.c.ticket_id)
                .join(
                    ATTEMPTS,
                    and_(
                        ATTEMPTS.c.task_id == QUESTIONS.c.task_id,
                        ATTEMPTS.c.started_at <= QUESTIONS.c.created_at,
                        ATTEMPTS.c.status.in_(
                            [AttemptStatus.ACTIVE.value, AttemptStatus.REPORTED.value]
                        ),
                    ),
                )
                .where(
                    QUESTIONS.c.organization_id == self._org,
                    QUESTIONS.c.answered_at.is_(None),
                    TASKS.c.state.in_(
                        [
                            TaskState.TAKEN.value,
                            TaskState.ASKING.value,
                            TaskState.IN_REVIEW.value,
                        ]
                    ),
                )
                .order_by(QUESTIONS.c.created_at.asc())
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


def find_connection_by_token_hash(
    connection: Connection, token_hash: str
) -> AgentConnection | None:
    """Look up an agent connection across organizations by its hashed bearer token."""
    row = (
        connection.execute(select(CONNECTIONS).where(CONNECTIONS.c.token_hash == token_hash))
        .mappings()
        .first()
    )
    return _to_connection(row) if row else None


def _to_connection(row: RowMapping) -> AgentConnection:
    return AgentConnection(
        id=str(row["id"]),
        organization_id=str(row["organization_id"]),
        name=str(row["name"]),
        project_ids=tuple(str(pid) for pid in (row["project_ids"] or [])),
        expires_at=row["expires_at"],
        revoked_at=row["revoked_at"],
        last_seen_at=row["last_seen_at"],
        created_by=str(row["created_by"]),
        created_at=row["created_at"],
    )


def _to_task(row: RowMapping) -> AgentTaskRow:
    return AgentTaskRow(
        id=str(row["id"]),
        organization_id=str(row["organization_id"]),
        project_id=str(row["project_id"]),
        ticket_id=str(row["ticket_id"]),
        state=TaskState(str(row["state"])),
        repository=str(row["repository"]),
        branch=str(row["branch"]),
        for_agent=str(row["for_agent"]) if row["for_agent"] is not None else None,
        attachments=tuple(str(item) for item in (row["attachments"] or [])),
        limits=dict(row["limits"] or {}),
        agent_name=str(row["agent_name"]) if row["agent_name"] is not None else None,
        agent_model=str(row["agent_model"]) if row["agent_model"] is not None else None,
        agent_computer=str(row["agent_computer"]) if row["agent_computer"] is not None else None,
        connection_id=str(row["connection_id"]) if row["connection_id"] is not None else None,
        last_word=str(row["last_word"]),
        last_seen_at=row["last_seen_at"],
        version=int(row["version"]),
        created_by=str(row["created_by"]),
        created_at=row["created_at"],
        changed_files=tuple(str(item) for item in (row.get("changed_files") or [])),
        file_warnings=tuple(str(item) for item in (row.get("file_warnings") or [])),
    )


def _to_attempt(row: RowMapping) -> AgentAttempt:
    raw_checks = row.get("checks") or []
    checks = tuple(
        ReportedCheck(
            name=str(item["name"]),
            result=CheckResult(str(item["result"])),
            note=str(item.get("note", "")),
        )
        for item in raw_checks
    )
    return AgentAttempt(
        id=str(row["id"]),
        task_id=str(row["task_id"]),
        project_id=str(row["project_id"]),
        connection_id=str(row["connection_id"]) if row["connection_id"] is not None else None,
        agent_name=str(row["agent_name"]),
        agent_model=str(row["agent_model"]),
        agent_computer=str(row["agent_computer"]),
        branch=str(row["branch"]),
        started_at=row["started_at"],
        ended_at=row["ended_at"],
        summary=str(row["summary"]),
        status=AttemptStatus(str(row["status"])),
        commits=tuple(str(item) for item in (row.get("commits") or [])),
        checks=checks,
        no_checks_reason=str(row.get("no_checks_reason") or ""),
        problems=str(row.get("problems") or ""),
        not_done=tuple(str(item) for item in (row.get("not_done") or [])),
        runs=tuple(str(item) for item in (row.get("runs") or [])),
        artifacts=tuple(str(item) for item in (row.get("artifacts") or [])),
        pull_requests=tuple(str(item) for item in (row.get("pull_requests") or [])),
        source=str(row.get("source") or ATTEMPT_SOURCE),
    )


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

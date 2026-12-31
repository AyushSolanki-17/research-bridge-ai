"""SQLAlchemy Core storage for agent connections, tasks, attempts, and questions."""

from collections.abc import Sequence
from datetime import datetime
from typing import Any

from sqlalchemy import (
    Connection,
    and_,
    insert,
    select,
    update,
)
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
from research_bridge_server.database.tables.agent_connections import agent_connections_table
from research_bridge_server.database.tables.agent_tasks import (
    agent_activity_table,
    agent_attempts_table,
    agent_questions_table,
    agent_tasks_table,
)
from research_bridge_server.database.tables.tickets import tickets_table


class AgentRepository:
    """Database access for one organization's agent queue."""

    def __init__(self, connection: Connection, organization_id: str) -> None:
        self._conn = connection
        self._org = organization_id

    def add_connection(self, item: AgentConnection, token_hash: str) -> None:
        """Save a new agent connection."""
        self._conn.execute(
            insert(agent_connections_table).values(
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
                select(agent_connections_table)
                .where(agent_connections_table.c.organization_id == self._org)
                .order_by(agent_connections_table.c.created_at.desc())
            )
            .mappings()
            .all()
        )
        return [_to_connection(row) for row in rows]

    def find_connection(self, connection_id: str) -> AgentConnection | None:
        """Find one connection by ID within this organization."""
        row = (
            self._conn.execute(
                select(agent_connections_table).where(
                    agent_connections_table.c.organization_id == self._org,
                    agent_connections_table.c.id == connection_id,
                )
            )
            .mappings()
            .first()
        )
        return _to_connection(row) if row else None

    def revoke_connection(self, connection_id: str, now: datetime) -> bool:
        """Mark a connection as revoked. Returns whether a row was updated."""
        result = self._conn.execute(
            update(agent_connections_table)
            .where(
                agent_connections_table.c.organization_id == self._org,
                agent_connections_table.c.id == connection_id,
                agent_connections_table.c.revoked_at.is_(None),
            )
            .values(revoked_at=now)
        )
        return bool(result.rowcount)

    def touch_connection(self, connection_id: str, now: datetime) -> None:
        """Record when a connection was last used."""
        self._conn.execute(
            update(agent_connections_table)
            .where(agent_connections_table.c.id == connection_id)
            .values(last_seen_at=now)
        )

    def add_task(self, task: AgentTaskRow) -> None:
        """Insert a queued task."""
        self._conn.execute(
            insert(agent_tasks_table).values(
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
        query = select(agent_tasks_table).where(
            agent_tasks_table.c.organization_id == self._org, agent_tasks_table.c.id == task_id
        )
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
        conditions: list[Any] = [agent_tasks_table.c.organization_id == self._org]
        if project_ids is not None:
            conditions.append(agent_tasks_table.c.project_id.in_(list(project_ids)))
        if state is not None:
            conditions.append(agent_tasks_table.c.state == state.value)
        rows = (
            self._conn.execute(
                select(agent_tasks_table)
                .where(and_(*conditions))
                .order_by(agent_tasks_table.c.created_at.asc())
            )
            .mappings()
            .all()
        )
        return [_to_task(row) for row in rows]

    def find_latest_task_for_ticket(self, ticket_id: str) -> AgentTaskRow | None:
        """Find the newest task for a ticket within this organization."""
        row = (
            self._conn.execute(
                select(agent_tasks_table)
                .where(
                    agent_tasks_table.c.organization_id == self._org,
                    agent_tasks_table.c.ticket_id == ticket_id,
                )
                .order_by(agent_tasks_table.c.created_at.desc())
            )
            .mappings()
            .first()
        )
        return _to_task(row) if row else None

    def update_latest_attempt_status(self, task_id: str, status: AttemptStatus) -> None:
        """Set what a person decided about the newest attempt, if it reached them."""
        latest = (
            self._conn.execute(
                select(agent_attempts_table.c.id, agent_attempts_table.c.status)
                .where(
                    agent_attempts_table.c.organization_id == self._org,
                    agent_attempts_table.c.task_id == task_id,
                )
                .order_by(agent_attempts_table.c.started_at.desc())
            )
            .mappings()
            .first()
        )
        reached = {AttemptStatus.ACTIVE.value, AttemptStatus.REPORTED.value}
        if latest is None or str(latest["status"]) not in reached:
            return
        self._conn.execute(
            update(agent_attempts_table)
            .where(
                agent_attempts_table.c.organization_id == self._org,
                agent_attempts_table.c.id == str(latest["id"]),
            )
            .values(status=status.value)
        )

    def list_open_tasks_in_repository(self, task: AgentTaskRow) -> list[AgentTaskRow]:
        """List the other unfinished tasks in the same repository as this one.

        Tasks without a named repository are compared within their project.
        """
        conditions: list[Any] = [
            agent_tasks_table.c.organization_id == self._org,
            agent_tasks_table.c.repository == task.repository,
            agent_tasks_table.c.id != task.id,
            agent_tasks_table.c.state.in_(
                [TaskState.TAKEN.value, TaskState.ASKING.value, TaskState.IN_REVIEW.value]
            ),
        ]
        if not task.repository:
            conditions.append(agent_tasks_table.c.project_id == task.project_id)
        rows = (
            self._conn.execute(select(agent_tasks_table).where(and_(*conditions))).mappings().all()
        )
        return [_to_task(row) for row in rows]

    def is_branch_in_use(self, repository: str, branch: str) -> bool:
        """Whether an unfinished task already has this branch in this repository."""
        row = self._conn.execute(
            select(agent_tasks_table.c.id).where(
                agent_tasks_table.c.organization_id == self._org,
                agent_tasks_table.c.repository == repository,
                agent_tasks_table.c.branch == branch,
                agent_tasks_table.c.state != TaskState.APPROVED.value,
            )
        ).first()
        return row is not None

    def revoke_connections_by(self, person_id: str, now: datetime) -> None:
        """Cancel every connection that one person made."""
        self._conn.execute(
            update(agent_connections_table)
            .where(
                agent_connections_table.c.organization_id == self._org,
                agent_connections_table.c.created_by == person_id,
                agent_connections_table.c.revoked_at.is_(None),
            )
            .values(revoked_at=now)
        )

    def has_open_task_for_ticket(self, ticket_id: str) -> bool:
        """Whether there is already a non-approved task for this ticket."""
        row = self._conn.execute(
            select(agent_tasks_table.c.id).where(
                agent_tasks_table.c.organization_id == self._org,
                agent_tasks_table.c.ticket_id == ticket_id,
                agent_tasks_table.c.state != TaskState.APPROVED.value,
            )
        ).first()
        return row is not None

    def update_task(self, task_id: str, **values: object) -> None:
        """Update columns on a task belonging to this organization and bump its version."""
        cleaned = {
            key: (val.value if isinstance(val, TaskState) else val) for key, val in values.items()
        }
        self._conn.execute(
            update(agent_tasks_table)
            .where(
                agent_tasks_table.c.organization_id == self._org, agent_tasks_table.c.id == task_id
            )
            .values(version=agent_tasks_table.c.version + 1, **cleaned)
        )

    def add_attempt(self, attempt: AgentAttempt) -> None:
        """Insert a new attempt row."""
        self._conn.execute(
            insert(agent_attempts_table).values(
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
                select(agent_attempts_table).where(
                    agent_attempts_table.c.organization_id == self._org,
                    agent_attempts_table.c.task_id == task_id,
                    agent_attempts_table.c.status == AttemptStatus.ACTIVE.value,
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
            update(agent_attempts_table)
            .where(
                agent_attempts_table.c.organization_id == self._org,
                agent_attempts_table.c.id == active.id,
            )
            .values(runs=merged)
        )

    def append_commits_to_active_attempt(self, task_id: str, new_commits: Sequence[str]) -> None:
        """Attach commit hashes reported during progress so they stay if taken back."""
        active = self.find_active_attempt(task_id)
        if active is None or not new_commits:
            return
        merged = list(dict.fromkeys([*active.commits, *new_commits]))
        self._conn.execute(
            update(agent_attempts_table)
            .where(
                agent_attempts_table.c.organization_id == self._org,
                agent_attempts_table.c.id == active.id,
            )
            .values(commits=merged)
        )

    def list_attempts_for_ticket(self, ticket_id: str) -> list[AgentAttempt]:
        """List every attempt across all tasks for one ticket, oldest first."""
        rows = (
            self._conn.execute(
                select(agent_attempts_table)
                .join(agent_tasks_table, agent_tasks_table.c.id == agent_attempts_table.c.task_id)
                .where(
                    agent_attempts_table.c.organization_id == self._org,
                    agent_tasks_table.c.ticket_id == ticket_id,
                )
                .order_by(agent_attempts_table.c.started_at.asc())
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
            update(agent_attempts_table)
            .where(
                agent_attempts_table.c.organization_id == self._org,
                agent_attempts_table.c.id == active.id,
            )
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
            insert(agent_activity_table).values(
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
            agent_activity_table.c.organization_id == self._org,
            agent_activity_table.c.project_id == project_id,
        ]
        if after is not None:
            conditions.append(agent_activity_table.c.at > after)
        rows = (
            self._conn.execute(
                select(agent_activity_table)
                .where(and_(*conditions))
                .order_by(agent_activity_table.c.at.asc())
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
                select(agent_attempts_table)
                .where(
                    agent_attempts_table.c.organization_id == self._org,
                    agent_attempts_table.c.task_id == task_id,
                )
                .order_by(agent_attempts_table.c.started_at.asc())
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
            update(agent_attempts_table)
            .where(
                agent_attempts_table.c.organization_id == self._org,
                agent_attempts_table.c.task_id == task_id,
                agent_attempts_table.c.status == AttemptStatus.ACTIVE.value,
            )
            .values(**values)
        )

    def add_question(self, question: AgentQuestion) -> None:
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

    def find_question(self, question_id: str) -> AgentQuestion | None:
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

    def list_questions(self, task_id: str) -> list[AgentQuestion]:
        """List questions for a task, oldest first."""
        rows = (
            self._conn.execute(
                select(agent_questions_table)
                .where(
                    agent_questions_table.c.organization_id == self._org,
                    agent_questions_table.c.task_id == task_id,
                )
                .order_by(agent_questions_table.c.created_at.asc())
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

    def list_open_question_notices(self) -> list[OpenQuestionNotice]:
        """Return unanswered agent questions across this organization, oldest first."""
        rows = (
            self._conn.execute(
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
                    agent_questions_table.c.organization_id == self._org,
                    agent_questions_table.c.answered_at.is_(None),
                    agent_tasks_table.c.state.in_(
                        [
                            TaskState.TAKEN.value,
                            TaskState.ASKING.value,
                            TaskState.IN_REVIEW.value,
                        ]
                    ),
                )
                .order_by(agent_questions_table.c.created_at.asc())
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
        connection.execute(
            select(agent_connections_table).where(
                agent_connections_table.c.token_hash == token_hash
            )
        )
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

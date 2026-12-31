"""Reads and writes the attempts of one organization."""

from collections.abc import Sequence
from datetime import datetime
from typing import Any

from sqlalchemy import Connection, insert, select, update
from sqlalchemy.engine import RowMapping

from research_bridge_server.agent_tasks.models import (
    ATTEMPT_SOURCE,
    AgentAttempt,
    AttemptStatus,
    CheckResult,
    ReportedCheck,
    WorkReport,
)
from research_bridge_server.database.tables.agent_tasks import (
    agent_attempts_table,
    agent_tasks_table,
)


class AttemptRepository:
    """Reads and writes the attempts of one organization."""

    def __init__(self, connection: Connection, organization_id: str) -> None:
        self._conn = connection
        self._org = organization_id

    def add(self, attempt: AgentAttempt) -> None:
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
                checks=_check_values(attempt.checks),
                no_checks_reason=attempt.no_checks_reason,
                problems=attempt.problems,
                not_done=list(attempt.not_done),
                runs=list(attempt.runs),
                artifacts=list(attempt.artifacts),
                pull_requests=list(attempt.pull_requests),
                source=attempt.source,
            )
        )

    def find_active(self, task_id: str) -> AgentAttempt | None:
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

    def list_for_tasks(self, task_ids: Sequence[str]) -> list[AgentAttempt]:
        """List the attempts of these tasks, oldest first."""
        rows = (
            self._conn.execute(
                select(agent_attempts_table)
                .where(
                    agent_attempts_table.c.organization_id == self._org,
                    agent_attempts_table.c.task_id.in_(task_ids),
                )
                .order_by(agent_attempts_table.c.started_at.asc())
            )
            .mappings()
            .all()
        )
        return [_to_attempt(row) for row in rows]

    def list_for_ticket(self, ticket_id: str) -> list[AgentAttempt]:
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

    def append_runs(self, task_id: str, new_runs: Sequence[str]) -> None:
        """Attach run IDs reported during progress updates to the active attempt."""
        active = self.find_active(task_id)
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

    def append_commits(self, task_id: str, new_commits: Sequence[str]) -> None:
        """Attach commit hashes reported during progress so they stay if taken back."""
        active = self.find_active(task_id)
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

    def close(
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

    def close_with_report(
        self, task_id: str, report: WorkReport, now: datetime
    ) -> AgentAttempt | None:
        """Close the active attempt with a full structured work report."""
        active = self.find_active(task_id)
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
                checks=_check_values(report.checks),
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

    def set_latest_status(self, task_id: str, status: AttemptStatus) -> None:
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


def _check_values(checks: Sequence[ReportedCheck]) -> list[dict[str, str]]:
    return [
        {"name": check.name, "result": check.result.value, "note": check.note} for check in checks
    ]

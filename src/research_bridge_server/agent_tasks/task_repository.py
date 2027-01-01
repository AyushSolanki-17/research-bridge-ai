"""Reads and writes the tasks of one organization."""

from collections.abc import Sequence
from typing import Any

from sqlalchemy import Connection, and_, insert, select, update
from sqlalchemy.engine import RowMapping

from research_bridge_server.agent_tasks.models import AgentTaskRow, TaskState
from research_bridge_server.database.tables.agent_tasks import agent_tasks_table


class TaskRepository:
    """Reads and writes the tasks of one organization."""

    def __init__(self, connection: Connection, organization_id: str) -> None:
        self._conn = connection
        self._org = organization_id

    def add_all(self, tasks: Sequence[AgentTaskRow]) -> None:
        """Save new tasks."""
        if tasks:
            self._conn.execute(insert(agent_tasks_table), [_to_values(task) for task in tasks])

    def branches_in_use(self, repository: str, branches: Sequence[str]) -> set[str]:
        """Return those of these branches that an unfinished task in this repository has."""
        found = self._conn.scalars(
            select(agent_tasks_table.c.branch).where(
                agent_tasks_table.c.organization_id == self._org,
                agent_tasks_table.c.repository == repository,
                agent_tasks_table.c.branch.in_(branches),
                agent_tasks_table.c.state != TaskState.APPROVED.value,
            )
        )
        return set(found)

    def tickets_with_open_task(self, ticket_ids: Sequence[str]) -> set[str]:
        """Return those of these tickets that have an unfinished task."""
        found = self._conn.scalars(
            select(agent_tasks_table.c.ticket_id).where(
                agent_tasks_table.c.organization_id == self._org,
                agent_tasks_table.c.ticket_id.in_(ticket_ids),
                agent_tasks_table.c.state != TaskState.APPROVED.value,
            )
        )
        return set(found)

    def find(self, task_id: str, *, for_update: bool = False) -> AgentTaskRow | None:
        """Find one task by ID within this organization, optionally locking its row."""
        query = select(agent_tasks_table).where(
            agent_tasks_table.c.organization_id == self._org, agent_tasks_table.c.id == task_id
        )
        if for_update:
            query = query.with_for_update()
        row = self._conn.execute(query).mappings().first()
        return _to_task(row) if row else None

    def list_all(
        self,
        *,
        project_ids: Sequence[str] | None = None,
    ) -> list[AgentTaskRow]:
        """List tasks in this organization oldest first. None means every project."""
        conditions: list[Any] = [agent_tasks_table.c.organization_id == self._org]
        if project_ids is not None:
            conditions.append(agent_tasks_table.c.project_id.in_(list(project_ids)))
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

    def find_latest_for_ticket(self, ticket_id: str) -> AgentTaskRow | None:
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

    def list_open_beside(self, task: AgentTaskRow) -> list[AgentTaskRow]:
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

    def update(self, task_id: str, **values: object) -> None:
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

    def has_active_in_sprint(self, sprint_id: str) -> bool:
        """Return whether any agent is actively working on a ticket in this sprint."""
        from research_bridge_server.agent_tasks.models import ACTIVE_STATES
        from research_bridge_server.database.tables.tickets import tickets_table

        active_values = [state.value for state in ACTIVE_STATES]
        found = self._conn.scalar(
            select(agent_tasks_table.c.id)
            .join(tickets_table, tickets_table.c.id == agent_tasks_table.c.ticket_id)
            .where(agent_tasks_table.c.organization_id == self._org)
            .where(tickets_table.c.organization_id == self._org)
            .where(tickets_table.c.sprint_id == sprint_id)
            .where(agent_tasks_table.c.state.in_(active_values))
            .limit(1)
        )
        return found is not None

    def changed_files_for_tickets(self, ticket_ids: Sequence[str]) -> set[str]:
        """Return union of changed_files reported on tasks for the given ticket IDs."""
        if not ticket_ids:
            return set()
        rows = self._conn.scalars(
            select(agent_tasks_table.c.changed_files)
            .where(agent_tasks_table.c.organization_id == self._org)
            .where(agent_tasks_table.c.ticket_id.in_(ticket_ids))
        ).all()
        files: set[str] = set()
        for entry in rows:
            if isinstance(entry, list):
                files.update(str(path) for path in entry if path)
        return files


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


def _to_values(task: AgentTaskRow) -> dict[str, object]:
    return {
        "id": task.id,
        "organization_id": task.organization_id,
        "project_id": task.project_id,
        "ticket_id": task.ticket_id,
        "state": task.state.value,
        "repository": task.repository,
        "branch": task.branch,
        "for_agent": task.for_agent,
        "attachments": list(task.attachments),
        "limits": task.limits,
        "agent_name": task.agent_name,
        "agent_model": task.agent_model,
        "agent_computer": task.agent_computer,
        "connection_id": task.connection_id,
        "last_word": task.last_word,
        "last_seen_at": task.last_seen_at,
        "version": task.version,
        "created_by": task.created_by,
        "created_at": task.created_at,
        "changed_files": list(task.changed_files),
        "file_warnings": list(task.file_warnings),
    }

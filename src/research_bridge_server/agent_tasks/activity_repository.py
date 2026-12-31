"""Reads and writes what agents did in one organization."""

from datetime import datetime
from typing import Any

from sqlalchemy import Connection, and_, insert, select

from research_bridge_server.agent_tasks.models import AgentActivity
from research_bridge_server.database.tables.agent_tasks import agent_activity_table


class ActivityRepository:
    """Reads and writes what agents did in one organization."""

    def __init__(self, connection: Connection, organization_id: str) -> None:
        self._conn = connection
        self._org = organization_id

    def add(self, item: AgentActivity) -> None:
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

    def list_for_project(
        self, project_id: str, after: datetime | None = None
    ) -> list[AgentActivity]:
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

"""Reads and writes sprints."""

from collections.abc import Sequence
from datetime import datetime
from typing import Any

from sqlalchemy import (
    Connection,
    Row,
    insert,
    select,
    update,
)

from research_bridge_server.database.tables.sprints import sprints_table
from research_bridge_server.sprints.models import Sprint, SprintPart, SprintPlanState


class SprintRepository:
    """Repository of sprints. It sees only the records of one organization."""

    def __init__(self, connection: Connection, organization_id: str) -> None:
        self._connection = connection
        self._organization_id = organization_id

    def list_all(self, project_id: str) -> Sequence[Sprint]:
        """Return the sprints of a project, in order."""
        rows = self._connection.execute(
            select(sprints_table)
            .where(sprints_table.c.organization_id == self._organization_id)
            .where(sprints_table.c.project_id == project_id)
            .order_by(sprints_table.c.position)
        )
        return [_to_sprint(row) for row in rows]

    def project_of(self, sprint_id: str) -> str | None:
        """Return the ID of the sprint's project, or None if there is no such sprint."""
        project_id: str | None = self._connection.scalar(
            select(sprints_table.c.project_id)
            .where(sprints_table.c.organization_id == self._organization_id)
            .where(sprints_table.c.id == sprint_id)
        )
        return project_id

    def add(self, sprint: Sprint, created_at: datetime) -> None:
        """Save a new sprint."""
        self._connection.execute(
            insert(sprints_table).values(
                id=sprint.id,
                organization_id=self._organization_id,
                project_id=sprint.project_id,
                created_at=created_at,
                **_columns(sprint),
            )
        )

    def save(self, sprint: Sprint) -> None:
        """Write a changed sprint. Lock its project first."""
        self._connection.execute(
            update(sprints_table)
            .where(sprints_table.c.organization_id == self._organization_id)
            .where(sprints_table.c.id == sprint.id)
            .values(**_columns(sprint))
        )


def _columns(sprint: Sprint) -> dict[str, object]:
    return {
        "title": sprint.title,
        "goal": sprint.goal,
        "position": sprint.order,
        "start_date": sprint.start_date,
        "end_date": sprint.end_date,
        "plan_state": sprint.plan_state.value,
        "started_at": sprint.started_at,
        "finished_at": sprint.finished_at,
        "parts": [
            {"number": part.number, "ticket_ids": list(part.ticket_ids)} for part in sprint.parts
        ],
    }


def _to_sprint(row: Row[tuple[Any, ...]]) -> Sprint:
    raw_parts = row.parts or []
    parts = tuple(
        SprintPart(number=int(entry["number"]), ticket_ids=tuple(entry["ticket_ids"]))
        for entry in raw_parts
    )
    return Sprint(
        id=row.id,
        project_id=row.project_id,
        title=row.title,
        goal=row.goal,
        order=row.position,
        start_date=row.start_date,
        end_date=row.end_date,
        plan_state=SprintPlanState(row.plan_state),
        started_at=row.started_at,
        finished_at=row.finished_at,
        parts=parts,
    )

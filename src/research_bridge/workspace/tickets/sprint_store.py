"""Reads and writes sprints."""

from collections.abc import Sequence
from datetime import datetime

from sqlalchemy import (
    Column,
    Connection,
    DateTime,
    Integer,
    MetaData,
    Table,
    Text,
    insert,
    select,
    update,
)

from research_bridge.workspace.tickets.sprints import Sprint

_sprints = Table(
    "sprints",
    MetaData(),
    Column("id", Text),
    Column("organization_id", Text),
    Column("project_id", Text),
    Column("title", Text),
    Column("goal", Text),
    Column("position", Integer),
    Column("created_at", DateTime(timezone=True)),
)


class SprintStore:
    """Repository of sprints. It sees only the records of one organization."""

    def __init__(self, connection: Connection, organization_id: str) -> None:
        self._connection = connection
        self._organization_id = organization_id

    def list_all(self, project_id: str) -> Sequence[Sprint]:
        """Return the sprints of a project, in order."""
        rows = self._connection.execute(
            select(_sprints)
            .where(_sprints.c.organization_id == self._organization_id)
            .where(_sprints.c.project_id == project_id)
            .order_by(_sprints.c.position)
        )
        return [
            Sprint(
                id=row.id,
                project_id=row.project_id,
                title=row.title,
                goal=row.goal,
                order=row.position,
            )
            for row in rows
        ]

    def project_of(self, sprint_id: str) -> str | None:
        """Return the ID of the sprint's project, or None if there is no such sprint."""
        project_id: str | None = self._connection.scalar(
            select(_sprints.c.project_id)
            .where(_sprints.c.organization_id == self._organization_id)
            .where(_sprints.c.id == sprint_id)
        )
        return project_id

    def add(self, sprint: Sprint, created_at: datetime) -> None:
        """Save a new sprint."""
        self._connection.execute(
            insert(_sprints).values(
                id=sprint.id,
                organization_id=self._organization_id,
                project_id=sprint.project_id,
                title=sprint.title,
                goal=sprint.goal,
                position=sprint.order,
                created_at=created_at,
            )
        )

    def save(self, sprint: Sprint) -> None:
        """Write a changed sprint. Lock its project first."""
        self._connection.execute(
            update(_sprints)
            .where(_sprints.c.organization_id == self._organization_id)
            .where(_sprints.c.id == sprint.id)
            .values(title=sprint.title, goal=sprint.goal, position=sprint.order)
        )

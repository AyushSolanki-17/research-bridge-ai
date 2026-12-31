"""Writes milestones. They are read together with their project."""

from datetime import datetime

from sqlalchemy import Connection, delete, insert, update

from research_bridge_server.database.tables.projects import milestones_table
from research_bridge_server.projects.models import Milestone


class MilestoneRepository:
    """Milestones of one organization."""

    def __init__(self, connection: Connection, organization_id: str) -> None:
        self._connection = connection
        self._organization_id = organization_id

    def add(self, project_id: str, milestone: Milestone, created_at: datetime) -> None:
        """Save a new milestone."""
        self._connection.execute(
            insert(milestones_table).values(
                id=milestone.id,
                organization_id=self._organization_id,
                project_id=project_id,
                name=milestone.name,
                due_on=milestone.due_on,
                done_at=milestone.done_at,
                created_at=created_at,
            )
        )

    def save(self, milestone: Milestone) -> None:
        """Write a changed milestone. Lock its project first."""
        self._connection.execute(
            update(milestones_table)
            .where(milestones_table.c.organization_id == self._organization_id)
            .where(milestones_table.c.id == milestone.id)
            .values(name=milestone.name, due_on=milestone.due_on, done_at=milestone.done_at)
        )

    def delete(self, milestone_id: str) -> None:
        """Remove a milestone for good."""
        self._connection.execute(
            delete(milestones_table)
            .where(milestones_table.c.organization_id == self._organization_id)
            .where(milestones_table.c.id == milestone_id)
        )

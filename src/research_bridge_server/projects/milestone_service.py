"""What a person can do with the milestones of a project."""

import logging
from datetime import datetime
from uuid import uuid4

from sqlalchemy import Connection

from research_bridge_server.core.identity import Person
from research_bridge_server.projects.exceptions import MilestoneNotFound
from research_bridge_server.projects.milestone_repository import MilestoneRepository
from research_bridge_server.projects.models import Milestone, Project
from research_bridge_server.projects.schemas import CreateMilestoneRequest, UpdateMilestoneRequest
from research_bridge_server.projects.service import ProjectService

logger = logging.getLogger(__name__)


class MilestoneService:
    """Milestones of the person's organization, inside one transaction."""

    def __init__(
        self, connection: Connection, person: Person, now: datetime, projects: ProjectService
    ) -> None:
        self._store = MilestoneRepository(connection, person.organization_id)
        self._now = now
        self._projects = projects

    def add(self, project_id: str, new: CreateMilestoneRequest) -> Project:
        """Add a milestone and return the project with it. Raises ProjectNotFound."""
        self._projects.lock(project_id)
        milestone = Milestone(str(uuid4()), new["name"], new.get("due_on"), done_at=None)
        self._store.add(project_id, milestone, self._now)
        self._log("milestone added", project_id, milestone.id)
        return self._projects.find(project_id)

    def change(
        self, project_id: str, milestone_id: str, changes: UpdateMilestoneRequest
    ) -> Project:
        """Rename, move, finish or reopen a milestone, and return its project.

        Raises ProjectNotFound or MilestoneNotFound.
        """
        milestone = self._lock(project_id, milestone_id)
        done_at = milestone.done_at
        if "done" in changes:
            # Finishing it again keeps the first date.
            done_at = (done_at or self._now) if changes["done"] else None
        changed = Milestone(
            id=milestone.id,
            name=changes.get("name", milestone.name),
            due_on=changes.get("due_on", milestone.due_on),
            done_at=done_at,
        )
        self._store.save(changed)
        self._log("milestone changed", project_id, milestone_id)
        return self._projects.find(project_id)

    def delete(self, project_id: str, milestone_id: str) -> Project:
        """Remove a milestone and return its project.

        Raises ProjectNotFound or MilestoneNotFound.
        """
        self._lock(project_id, milestone_id)
        self._store.delete(milestone_id)
        self._log("milestone deleted", project_id, milestone_id)
        return self._projects.find(project_id)

    def _lock(self, project_id: str, milestone_id: str) -> Milestone:
        for milestone in self._projects.lock(project_id).milestones:
            if milestone.id == milestone_id:
                return milestone
        raise MilestoneNotFound("There is no such milestone in this project. Reload the page.")

    def _log(self, event: str, project_id: str, milestone_id: str) -> None:
        logger.info(event, extra={"project_id": project_id, "milestone_id": milestone_id})

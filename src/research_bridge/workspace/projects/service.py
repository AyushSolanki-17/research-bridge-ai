"""What a person can do with projects. Web routes and other areas call this."""

import logging
from collections.abc import Sequence
from dataclasses import replace
from datetime import datetime
from uuid import uuid4

from sqlalchemy import Connection

from research_bridge.workspace.accounts.person import Person
from research_bridge.workspace.projects.errors import (
    MilestoneNotFound,
    ProjectNotFound,
    ShortNameTaken,
)
from research_bridge.workspace.projects.inputs import (
    MilestoneChanges,
    NewMilestone,
    NewProject,
    ProjectChanges,
)
from research_bridge.workspace.projects.models import Milestone, Project
from research_bridge.workspace.projects.store import ProjectStore

logger = logging.getLogger(__name__)


class ProjectService:
    """Projects of the person's organization, inside one transaction."""

    def __init__(self, connection: Connection, person: Person, now: datetime) -> None:
        self._store = ProjectStore(connection, person.organization_id)
        self._person = person
        self._now = now

    def list_all(self) -> Sequence[Project]:
        """Return every project, by name."""
        return self._store.list_all()

    def find(self, project_id: str) -> Project:
        """Return one project. Raises ProjectNotFound."""
        return self._found(project_id, self._store.find(project_id))

    def lock(self, project_id: str) -> Project:
        """Return one project that nobody else can change until this transaction ends.

        Areas call it before they change the project's records, so changes happen one by one.
        Raises ProjectNotFound.
        """
        return self._found(project_id, self._store.find(project_id, lock=True))

    def create(self, new: NewProject) -> Project:
        """Add a project. Raises ShortNameTaken."""
        project = Project(id=str(uuid4()), **new)
        if not self._store.add(project, created_by=self._person.id, created_at=self._now):
            raise ShortNameTaken(
                f"Another project already uses the short name {project.short_name}. Choose "
                "another one."
            )
        logger.info("project created", extra={"project_id": project.id})
        return project

    def change(self, project_id: str, changes: ProjectChanges) -> Project:
        """Change the name, goal or kind. Raises ProjectNotFound."""
        project = replace(self.lock(project_id), **changes)
        self._store.save(project)
        logger.info("project changed", extra={"project_id": project_id})
        return project

    def add_milestone(self, project_id: str, new: NewMilestone) -> Project:
        """Add a milestone and return the project with it. Raises ProjectNotFound."""
        self.lock(project_id)
        milestone = Milestone(str(uuid4()), new["name"], new.get("due_on"), done_at=None)
        self._store.add_milestone(project_id, milestone, self._now)
        self._log_milestone("milestone added", project_id, milestone.id)
        return self.find(project_id)

    def change_milestone(
        self, project_id: str, milestone_id: str, changes: MilestoneChanges
    ) -> Project:
        """Rename, move, finish or reopen a milestone, and return its project.

        Raises ProjectNotFound or MilestoneNotFound.
        """
        milestone = self._lock_milestone(project_id, milestone_id)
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
        self._store.save_milestone(changed)
        self._log_milestone("milestone changed", project_id, milestone_id)
        return self.find(project_id)

    def delete_milestone(self, project_id: str, milestone_id: str) -> Project:
        """Remove a milestone and return its project.

        Raises ProjectNotFound or MilestoneNotFound.
        """
        self._lock_milestone(project_id, milestone_id)
        self._store.delete_milestone(milestone_id)
        self._log_milestone("milestone deleted", project_id, milestone_id)
        return self.find(project_id)

    def _found(self, project_id: str, project: Project | None) -> Project:
        if project is None:
            raise ProjectNotFound("There is no such project. It may be in another organization.")
        return project

    def _lock_milestone(self, project_id: str, milestone_id: str) -> Milestone:
        for milestone in self.lock(project_id).milestones:
            if milestone.id == milestone_id:
                return milestone
        raise MilestoneNotFound("There is no such milestone in this project. Reload the page.")

    def _log_milestone(self, event: str, project_id: str, milestone_id: str) -> None:
        logger.info(event, extra={"project_id": project_id, "milestone_id": milestone_id})

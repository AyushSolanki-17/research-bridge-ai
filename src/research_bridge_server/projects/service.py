"""What a person can do with projects. Web routes and other areas call this."""

import logging
from collections.abc import Sequence
from dataclasses import replace
from datetime import datetime, timedelta
from uuid import uuid4

from sqlalchemy import Connection

from research_bridge_server.core.identity import Person
from research_bridge_server.projects.exceptions import (
    ProjectArchived,
    ProjectDeleted,
    ProjectNotFound,
    RecoveryExpired,
    ShortNameMismatch,
    ShortNameTaken,
)
from research_bridge_server.projects.models import Project, ProjectState
from research_bridge_server.projects.purge import RECOVERY_DAYS
from research_bridge_server.projects.repository import ProjectRepository
from research_bridge_server.projects.schemas import (
    CreateProjectRequest,
    UpdateProjectRequest,
)

logger = logging.getLogger(__name__)


class ProjectService:
    """Projects of the person's organization, inside one transaction."""

    def __init__(self, connection: Connection, person: Person, now: datetime) -> None:
        self._store = ProjectRepository(connection, person.organization_id)
        self._person = person
        self._now = now

    def list_all(self, state: ProjectState = ProjectState.ACTIVE) -> Sequence[Project]:
        """Return every project in the given state, by name."""
        return self._store.list_all(state)

    def find(self, project_id: str) -> Project:
        """Return one project. Raises ProjectNotFound."""
        return self._found(project_id, self._store.find(project_id))

    def lock(self, project_id: str) -> Project:
        """Return an active project that nobody else can change until this transaction ends.

        Areas call it before they change the project's records, so changes happen one by one and
        an archived or deleted project stays as it is.
        Raises ProjectNotFound, ProjectArchived or ProjectDeleted.
        """
        project = self._lock_any(project_id)
        if project.state is ProjectState.ARCHIVED:
            raise ProjectArchived("This project is archived. Unarchive it before making changes.")
        if project.state is ProjectState.DELETED:
            raise ProjectDeleted("This project is deleted. Restore it before making changes.")
        return project

    def create(self, new: CreateProjectRequest) -> Project:
        """Add a project. Raises ShortNameTaken."""
        project = Project(id=str(uuid4()), **new)
        if not self._store.add(project, created_by=self._person.id, created_at=self._now):
            raise ShortNameTaken(
                f"Another project already uses the short name {project.short_name}. Choose "
                "another one."
            )
        logger.info("project created", extra={"project_id": project.id})
        return project

    def change(self, project_id: str, changes: UpdateProjectRequest) -> Project:
        """Change the name, goal, kind or uses_epics. Raises ProjectNotFound or 409."""
        current = self.lock(project_id)
        project = replace(current, **changes)
        self._store.save(project)
        logger.info("project changed", extra={"project_id": project_id})
        return project

    def archive(self, project_id: str) -> Project:
        """Archive an active project so it is hidden from lists and read-only."""
        current = self._lock_any(project_id)
        if current.state is ProjectState.DELETED:
            raise ProjectDeleted("A deleted project cannot be archived. Restore it first.")
        if current.state is ProjectState.ARCHIVED:
            return current
        project = replace(current, state=ProjectState.ARCHIVED, archived_at=self._now)
        self._store.save(project)
        logger.info("project archived", extra={"project_id": project_id})
        return project

    def unarchive(self, project_id: str) -> Project:
        """Return an archived project to active."""
        current = self._lock_any(project_id)
        if current.state is ProjectState.DELETED:
            raise ProjectDeleted("A deleted project cannot be unarchived. Restore it first.")
        project = replace(current, state=ProjectState.ACTIVE, archived_at=None)
        self._store.save(project)
        logger.info("project unarchived", extra={"project_id": project_id})
        return project

    def delete(self, project_id: str, short_name: str) -> Project:
        """Soft-delete a project for 30 days after confirming its short name."""
        current = self._lock_any(project_id)
        if current.short_name != short_name:
            raise ShortNameMismatch(
                "The typed short name does not match this project. Nothing was deleted."
            )
        if current.state is ProjectState.DELETED:
            return current
        project = replace(
            current,
            state=ProjectState.DELETED,
            deleted_at=self._now,
            archived_at=None,
        )
        self._store.save(project)
        logger.info("project deleted", extra={"project_id": project_id})
        return project

    def restore(self, project_id: str) -> Project:
        """Restore a soft-deleted project within its 30-day recovery window."""
        current = self._lock_any(project_id)
        if current.state is not ProjectState.DELETED:
            return current
        if current.deleted_at is not None and self._now - current.deleted_at >= timedelta(
            days=RECOVERY_DAYS
        ):
            raise RecoveryExpired(
                "The 30-day recovery window for this project has passed. It cannot be restored."
            )
        project = replace(current, state=ProjectState.ACTIVE, deleted_at=None)
        self._store.save(project)
        logger.info("project restored", extra={"project_id": project_id})
        return project

    def _found(self, project_id: str, project: Project | None) -> Project:
        if project is None:
            raise ProjectNotFound("There is no such project. It may be in another organization.")
        return project

    def _lock_any(self, project_id: str) -> Project:
        return self._found(project_id, self._store.find(project_id, lock=True))

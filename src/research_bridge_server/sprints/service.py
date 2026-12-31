"""What a person can do with sprints. Web routes and other areas call this."""

from collections.abc import Sequence
from dataclasses import replace
from datetime import datetime
from uuid import uuid4

from sqlalchemy import Connection

from research_bridge_server.change_history.models import ChangeKind, Value, compare
from research_bridge_server.change_history.service import ChangeHistory
from research_bridge_server.core.identity import Person
from research_bridge_server.projects.models import Project
from research_bridge_server.projects.service import ProjectService
from research_bridge_server.sprints.exceptions import SprintNotFound
from research_bridge_server.sprints.models import Sprint, SprintOutlook
from research_bridge_server.sprints.progress import SprintProgress
from research_bridge_server.sprints.repository import SprintRepository
from research_bridge_server.sprints.schemas import CreateSprintRequest, UpdateSprintRequest


class SprintService:
    """Sprints of the person's organization, inside one transaction."""

    def __init__(
        self,
        connection: Connection,
        person: Person,
        now: datetime,
        projects: ProjectService,
        progress: SprintProgress,
    ) -> None:
        self._sprints = SprintRepository(connection, person.organization_id)
        self._history = ChangeHistory(connection, person, now)
        self._projects = projects
        self._progress = progress
        self._now = now

    def list_in(self, project: Project) -> Sequence[Sprint]:
        """Return the project's sprints in order, without looking at their tickets."""
        return self._sprints.list_all(project.id)

    def find_all(self, project_id: str) -> Sequence[SprintOutlook]:
        """Return the sprints in order, with whether each can start. Raises ProjectNotFound."""
        return self._outlooks(self._projects.find(project_id))

    def find(self, sprint_id: str) -> SprintOutlook:
        """Return one sprint. Raises SprintNotFound."""
        project = self._projects.find(self._project_of(sprint_id))
        return self._outlook(project, sprint_id)

    def create(self, project_id: str, new: CreateSprintRequest) -> SprintOutlook:
        """Add a sprint after the others. Raises ProjectNotFound."""
        project = self._projects.lock(project_id)
        order = len(self._sprints.list_all(project_id)) + 1
        sprint = Sprint(str(uuid4()), project_id, new["title"], new.get("goal", ""), order)
        self._sprints.add(sprint, self._now)
        self._history.record_sprint(project_id, sprint.id, ChangeKind.CREATED, "Created")
        return self._outlook(project, sprint.id)

    def change(self, sprint_id: str, changes: UpdateSprintRequest) -> SprintOutlook:
        """Change the title, goal or place. Raises SprintNotFound."""
        project = self._projects.lock(self._project_of(sprint_id))
        sprints = list(self._sprints.list_all(project.id))
        sprint = next(entry for entry in sprints if entry.id == sprint_id)
        changed = replace(
            sprint,
            title=changes.get("title", sprint.title),
            goal=changes.get("goal", sprint.goal),
            # A place after the last one is the last one.
            order=min(changes.get("order", sprint.order), len(sprints)),
        )
        fields = compare(_readable(sprint), _readable(changed))
        if not fields:
            return self._outlook(project, sprint_id)

        sprints.remove(sprint)
        sprints.insert(changed.order - 1, changed)
        for order, entry in enumerate(sprints, start=1):
            if entry is changed or entry.order != order:
                self._sprints.save(replace(entry, order=order))
        names = ", ".join(change.field for change in fields)
        self._history.record_sprint(
            project.id, sprint_id, ChangeKind.CHANGED, f"Changed {names}", fields
        )
        return self._outlook(project, sprint_id)

    def _project_of(self, sprint_id: str) -> str:
        project_id = self._sprints.project_of(sprint_id)
        if project_id is None:
            raise SprintNotFound("There is no such sprint. It may be in another organization.")
        return project_id

    def _outlooks(self, project: Project) -> Sequence[SprintOutlook]:
        return self._progress.outlooks(project, self.list_in(project))

    def _outlook(self, project: Project, sprint_id: str) -> SprintOutlook:
        return next(entry for entry in self._outlooks(project) if entry.sprint.id == sprint_id)


def _readable(sprint: Sprint) -> dict[str, Value]:
    return {"title": sprint.title, "goal": sprint.goal, "order": sprint.order}

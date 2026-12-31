"""Which tasks a caller may see and change."""

from dataclasses import dataclass

from sqlalchemy import Connection

from research_bridge_server.agent_connections.models import AgentCaller
from research_bridge_server.agent_tasks.activity_repository import ActivityRepository
from research_bridge_server.agent_tasks.attempt_repository import AttemptRepository
from research_bridge_server.agent_tasks.exceptions import (
    AgentForbidden,
    AgentTaskNotFound,
    TaskRefused,
)
from research_bridge_server.agent_tasks.models import ACTIVE_STATES, AgentTaskRow
from research_bridge_server.agent_tasks.question_repository import QuestionRepository
from research_bridge_server.agent_tasks.task_repository import TaskRepository
from research_bridge_server.projects.service import ProjectService


@dataclass(frozen=True, slots=True)
class TaskRecords:
    """The repositories of agent tasks, in one transaction."""

    tasks: TaskRepository
    attempts: AttemptRepository
    questions: QuestionRepository
    activity: ActivityRepository

    @classmethod
    def of(cls, connection: Connection, organization_id: str) -> "TaskRecords":
        """Open them for one organization."""
        return cls(
            tasks=TaskRepository(connection, organization_id),
            attempts=AttemptRepository(connection, organization_id),
            questions=QuestionRepository(connection, organization_id),
            activity=ActivityRepository(connection, organization_id),
        )


class TaskAccess:
    """Finds tasks for one caller. A task outside the caller's projects does not exist for them."""

    def __init__(self, records: TaskRecords, projects: ProjectService, caller: AgentCaller) -> None:
        self._records = records
        self._projects = projects
        self._caller = caller

    def require(self, task_id: str, *, for_update: bool = False) -> AgentTaskRow:
        """Return one task. Raises AgentTaskNotFound."""
        row = self._records.tasks.find(task_id, for_update=for_update)
        if row is None:
            raise AgentTaskNotFound("There is no such task. It may be in another organization.")
        if not self._caller.can_see_project(row.project_id):
            raise AgentTaskNotFound("There is no such task. It may be outside your token.")
        return row

    def lock(self, task_id: str) -> AgentTaskRow:
        """Lock the project, then the task. This order keeps two changes from deadlocking."""
        self._projects.lock(self.require(task_id).project_id)
        return self.require(task_id, for_update=True)

    def hold(self, task_id: str, attempt_id: str) -> AgentTaskRow:
        """Return the task, locked, if this attempt is the one that holds it now.

        Raises AgentTaskNotFound, TaskRefused or AgentForbidden.
        """
        row = self.lock(task_id)
        if row.state not in ACTIVE_STATES:
            raise TaskRefused(
                f"This task is '{row.state.value}'. Take a queued task before updating it."
            )
        if self._caller.connection_id not in {None, row.connection_id}:
            raise AgentForbidden("Another agent holds this task.")
        active = self._records.attempts.find_active(row.id)
        if active is None or active.id != attempt_id:
            raise AgentForbidden(
                "This attempt_id no longer holds the task. It was taken back and given to "
                "another attempt. Stop work on it."
            )
        return row

    def visible_project_ids(self, wanted: str | None) -> list[str] | None:
        """Return the projects to list tasks of. None means every project.

        Raises AgentForbidden or ProjectNotFound for a project that was asked for by name.
        """
        if wanted is not None:
            if not self._caller.can_see_project(wanted):
                raise AgentForbidden("Your agent token does not allow access to this project.")
            self._projects.find(wanted)
            return [wanted]
        allowed = self._caller.allowed_project_ids
        return None if allowed is None else sorted(allowed)

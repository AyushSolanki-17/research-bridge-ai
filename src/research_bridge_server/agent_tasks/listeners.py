"""What agent tasks do when something happens elsewhere, inside that area's transaction."""

from datetime import datetime

from sqlalchemy import Connection

from research_bridge_server.agent_connections.models import AgentCaller
from research_bridge_server.agent_tasks.access import TaskRecords
from research_bridge_server.agent_tasks.dependencies import build_agent_task_services
from research_bridge_server.core.identity import Person
from research_bridge_server.runs.events import RunReceived
from research_bridge_server.sprints.exceptions import SprintHasOpenAgentWork


def list_run_under_task(connection: Connection, event: RunReceived) -> None:
    """Listener: list a run that a script sent under the attempt that holds its task.

    A task that is unknown, in another project or not held is left alone: the run is still saved.
    """
    records = TaskRecords.of(connection, event.organization_id)
    task = records.tasks.find(event.task_id, for_update=True)
    if task is not None and task.project_id == event.project_id:
        records.attempts.append_runs(task.id, [event.run_id])


def follow_board_move(
    connection: Connection, person: Person, now: datetime, ticket_id: str
) -> None:
    """Listener: keep a ticket's task in step after a person moved the ticket."""
    build_agent_task_services(connection, AgentCaller(person), now).review.follow_ticket(ticket_id)


def refuse_finish_with_open_work(
    connection: Connection, organization_id: str, sprint_id: str
) -> None:
    """Guard: refuse to finish a sprint while an agent is actively working on one of its tickets."""
    records = TaskRecords.of(connection, organization_id)
    if records.tasks.has_active_in_sprint(sprint_id):
        raise SprintHasOpenAgentWork(
            "Cannot finish this sprint while an agent is actively working on a ticket in it. "
            "Wait for the agent to finish or take the task back first."
        )


def changed_files_since(
    connection: Connection, organization_id: str, project_id: str, since: datetime
) -> list[set[str]]:
    """Return what each task that was active since that time says it changed."""
    return TaskRecords.of(connection, organization_id).tasks.changed_files_since(project_id, since)

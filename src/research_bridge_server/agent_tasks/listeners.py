"""What agent tasks do when something happens elsewhere, inside that area's transaction."""

from datetime import datetime

from sqlalchemy import Connection

from research_bridge_server.agent_connections.models import AgentCaller
from research_bridge_server.agent_tasks.access import TaskRecords
from research_bridge_server.agent_tasks.dependencies import build_agent_task_services
from research_bridge_server.core.identity import Person
from research_bridge_server.runs.events import RunReceived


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

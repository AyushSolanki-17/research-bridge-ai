"""What agents do when something happens in another area. Each runs in that area's transaction."""

from datetime import datetime

from sqlalchemy import Connection

from research_bridge_server.agents.repository import AgentRepository
from research_bridge_server.agents.service import AgentService
from research_bridge_server.core.identity import Person
from research_bridge_server.people.events import AccessReduced


def revoke_tokens_of(connection: Connection, event: AccessReduced) -> None:
    """Listener: the agent tokens of a removed person end with their access."""
    if event.is_removed:
        AgentRepository(connection, event.organization_id).revoke_connections_by(
            event.person_id, event.at
        )


def link_run_to_task(
    connection: Connection, organization_id: str, project_id: str, task_id: str, run_id: str
) -> None:
    """List a run that a script sent under the attempt that holds its task.

    A task that is unknown, in another project or not held is left alone: the run is still saved.
    """
    store = AgentRepository(connection, organization_id)
    task = store.find_task(task_id, for_update=True)
    if task is not None and task.project_id == project_id:
        store.append_runs_to_active_attempt(task.id, [run_id])


def follow_board_move(
    connection: Connection, person: Person, now: datetime, ticket_id: str
) -> None:
    """Keep a ticket's task in step after a person moved the ticket on the board."""
    AgentService(connection, person, now).follow_ticket(ticket_id)

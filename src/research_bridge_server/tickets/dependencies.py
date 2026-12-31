"""Builds the ticket services, for a request or for another area."""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy import Connection

from research_bridge_server.change_history.service import ChangeHistory
from research_bridge_server.core.dependencies import CurrentPerson, CurrentTime, RequestTransaction
from research_bridge_server.core.identity import Person
from research_bridge_server.projects.dependencies import Projects
from research_bridge_server.projects.service import ProjectService
from research_bridge_server.sprints.service import SprintService
from research_bridge_server.tickets.editor import TicketEditor
from research_bridge_server.tickets.progress_service import TicketProgressService
from research_bridge_server.tickets.repository import TicketRepository
from research_bridge_server.tickets.service import TicketService
from research_bridge_server.tickets.sprint_progress import TicketSprintProgress


@dataclass(frozen=True, slots=True)
class TicketServices:
    """The two services of tickets, working in one transaction."""

    tickets: TicketService
    progress: TicketProgressService


def build_ticket_services(
    connection: Connection, person: Person, now: datetime, projects: ProjectService
) -> TicketServices:
    """Factory: connect the services with their repositories."""
    repository = TicketRepository(connection, person.organization_id)
    history = ChangeHistory(connection, person, now)
    progress = TicketSprintProgress(connection, person.organization_id)
    sprints = SprintService(connection, person, now, projects, progress)
    editor = TicketEditor(repository, projects, sprints, history, person, now)
    return TicketServices(
        tickets=TicketService(repository, editor, history, projects),
        progress=TicketProgressService(repository, editor),
    )


def ticket_services(
    transaction: RequestTransaction, person: CurrentPerson, now: CurrentTime, projects: Projects
) -> TicketServices:
    """Give a route both services for this request."""
    return build_ticket_services(transaction, person, now, projects)


type _Services = Annotated[TicketServices, Depends(ticket_services)]


def ticket_service(services: _Services) -> TicketService:
    """Give a route the service that reads and edits."""
    return services.tickets


def ticket_progress_service(services: _Services) -> TicketProgressService:
    """Give a route the service that moves and blocks."""
    return services.progress


type Tickets = Annotated[TicketService, Depends(ticket_service)]
type TicketProgress = Annotated[TicketProgressService, Depends(ticket_progress_service)]


def move_event(
    request: Request, transaction: RequestTransaction, person: CurrentPerson, now: CurrentTime
) -> Callable[[str], None]:
    """Event: tell the areas that follow a person's move, without depending on them."""

    def announce(ticket_id: str) -> None:
        for follow in request.app.state.after_ticket_move:
            follow(transaction, person, now, ticket_id)

    return announce


type Moved = Annotated[Callable[[str], None], Depends(move_event)]

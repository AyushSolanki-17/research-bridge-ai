"""Builds ImportService for requests."""

from typing import Annotated

from fastapi import Depends

from research_bridge_server.core.dependencies import CurrentPerson, CurrentTime, RequestTransaction
from research_bridge_server.imports.service import ImportService
from research_bridge_server.projects.dependencies import Projects
from research_bridge_server.sprints.dependencies import Sprints
from research_bridge_server.tickets.dependencies import Tickets


def import_service(
    transaction: RequestTransaction,
    person: CurrentPerson,
    now: CurrentTime,
    projects: Projects,
    tickets: Tickets,
    sprints: Sprints,
) -> ImportService:
    """Give a route the ImportService for this request."""
    return ImportService(transaction, person, now, projects, tickets, sprints)


type Imports = Annotated[ImportService, Depends(import_service)]

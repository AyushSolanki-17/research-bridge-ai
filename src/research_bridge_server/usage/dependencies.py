"""Builds UsageService for requests."""

from typing import Annotated

from fastapi import Depends

from research_bridge_server.core.dependencies import CurrentPerson, CurrentTime, RequestTransaction
from research_bridge_server.projects.dependencies import Projects
from research_bridge_server.tickets.dependencies import Tickets
from research_bridge_server.usage.service import UsageService


def usage_service(
    transaction: RequestTransaction,
    person: CurrentPerson,
    now: CurrentTime,
    projects: Projects,
    tickets: Tickets,
) -> UsageService:
    """Give a route the UsageService for this request."""
    return UsageService(transaction, person, now, projects, tickets)


type Usage = Annotated[UsageService, Depends(usage_service)]

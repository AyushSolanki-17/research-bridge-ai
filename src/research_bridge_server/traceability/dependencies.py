"""Gives routes and other areas the service of this folder."""

from typing import Annotated

from fastapi import Depends

from research_bridge_server.core.dependencies import CurrentPerson, CurrentTime, RequestTransaction
from research_bridge_server.projects.dependencies import Projects
from research_bridge_server.traceability.service import LinkService


def link_service(
    transaction: RequestTransaction,
    person: CurrentPerson,
    now: CurrentTime,
    projects: Projects,
) -> LinkService:
    """Give a route, or another area, the service for this request."""
    return LinkService(transaction, person, now, projects)


type Links = Annotated[LinkService, Depends(link_service)]

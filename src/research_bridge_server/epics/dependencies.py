"""Gives routes and other areas the service of this folder."""

from typing import Annotated

from fastapi import Depends

from research_bridge_server.core.dependencies import CurrentPerson, CurrentTime, RequestTransaction
from research_bridge_server.epics.service import EpicService
from research_bridge_server.projects.dependencies import Projects
from research_bridge_server.traceability.dependencies import Links


def epic_service(
    transaction: RequestTransaction,
    person: CurrentPerson,
    now: CurrentTime,
    projects: Projects,
    links: Links,
) -> EpicService:
    """Give a route, or another area, the service for this request."""
    return EpicService(transaction, person, now, projects, links)


type Epics = Annotated[EpicService, Depends(epic_service)]

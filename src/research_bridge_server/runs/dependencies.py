"""Gives routes and other areas the service of this folder."""

from typing import Annotated

from fastapi import Depends

from research_bridge_server.core.dependencies import CurrentPerson, CurrentTime, RequestTransaction
from research_bridge_server.projects.dependencies import Projects
from research_bridge_server.runs.service import RunService


def run_service(
    transaction: RequestTransaction,
    person: CurrentPerson,
    now: CurrentTime,
    projects: Projects,
) -> RunService:
    """Give a route, or another area, the service for this request."""
    return RunService(transaction, person, now, projects)


type Runs = Annotated[RunService, Depends(run_service)]

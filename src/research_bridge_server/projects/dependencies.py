"""Gives routes and other areas the service of this folder."""

from typing import Annotated

from fastapi import Depends

from research_bridge_server.core.dependencies import CurrentPerson, CurrentTime, RequestTransaction
from research_bridge_server.projects.milestone_service import MilestoneService
from research_bridge_server.projects.service import ProjectService


def project_service(
    transaction: RequestTransaction, person: CurrentPerson, now: CurrentTime
) -> ProjectService:
    """Give a route, or another area, the service for this request."""
    return ProjectService(transaction, person, now)


type Projects = Annotated[ProjectService, Depends(project_service)]


def milestone_service(
    transaction: RequestTransaction, person: CurrentPerson, now: CurrentTime, projects: Projects
) -> MilestoneService:
    """Give a route, or another area, the service for this request."""
    return MilestoneService(transaction, person, now, projects)


type Milestones = Annotated[MilestoneService, Depends(milestone_service)]

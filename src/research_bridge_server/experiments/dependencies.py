"""Gives routes and other areas the service of this folder."""

from typing import Annotated

from fastapi import Depends

from research_bridge_server.core.dependencies import CurrentPerson, CurrentTime, RequestTransaction
from research_bridge_server.experiments.service import ExperimentService
from research_bridge_server.hypotheses.dependencies import Hypotheses
from research_bridge_server.projects.dependencies import Projects


def experiment_service(
    transaction: RequestTransaction,
    person: CurrentPerson,
    now: CurrentTime,
    projects: Projects,
    hypotheses: Hypotheses,
) -> ExperimentService:
    """Give a route, or another area, the service for this request."""
    return ExperimentService(transaction, person, now, projects, hypotheses)


type Experiments = Annotated[ExperimentService, Depends(experiment_service)]

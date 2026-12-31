"""Gives routes and other areas the hypothesis service."""

from typing import Annotated

from fastapi import Depends

from research_bridge_server.core.dependencies import CurrentPerson, CurrentTime, RequestTransaction
from research_bridge_server.hypotheses.service import HypothesisService
from research_bridge_server.projects.dependencies import Projects
from research_bridge_server.questions.dependencies import Questions


def hypothesis_service(
    transaction: RequestTransaction,
    person: CurrentPerson,
    now: CurrentTime,
    projects: Projects,
    questions: Questions,
) -> HypothesisService:
    """Give a route, or another area, the service for this request."""
    return HypothesisService(transaction, person, now, projects, questions)


type Hypotheses = Annotated[HypothesisService, Depends(hypothesis_service)]

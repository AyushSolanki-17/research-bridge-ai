"""Gives routes and other areas the decision service."""

from typing import Annotated

from fastapi import Depends

from research_bridge_server.core.dependencies import CurrentPerson, CurrentTime, RequestTransaction
from research_bridge_server.decisions.service import DecisionService
from research_bridge_server.projects.dependencies import Projects
from research_bridge_server.questions.dependencies import Questions


def decision_service(
    transaction: RequestTransaction,
    person: CurrentPerson,
    now: CurrentTime,
    projects: Projects,
    questions: Questions,
) -> DecisionService:
    """Give a route, or another area, the service for this request."""
    return DecisionService(transaction, person, now, projects, questions)


type Decisions = Annotated[DecisionService, Depends(decision_service)]

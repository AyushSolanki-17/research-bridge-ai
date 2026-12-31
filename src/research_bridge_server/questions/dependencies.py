"""Gives routes and other areas the question service."""

from typing import Annotated

from fastapi import Depends

from research_bridge_server.core.dependencies import CurrentPerson, CurrentTime, RequestTransaction
from research_bridge_server.projects.dependencies import Projects
from research_bridge_server.questions.service import QuestionService


def question_service(
    transaction: RequestTransaction,
    person: CurrentPerson,
    now: CurrentTime,
    projects: Projects,
) -> QuestionService:
    """Give a route, or another area, the service for this request."""
    return QuestionService(transaction, person, now, projects)


type Questions = Annotated[QuestionService, Depends(question_service)]

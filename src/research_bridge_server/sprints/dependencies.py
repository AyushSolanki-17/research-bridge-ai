"""Builds the sprint service for a request."""

from typing import Annotated

from fastapi import Depends, Request

from research_bridge_server.core.dependencies import CurrentPerson, CurrentTime, RequestTransaction
from research_bridge_server.projects.dependencies import Projects
from research_bridge_server.sprints.progress import SprintProgress
from research_bridge_server.sprints.service import SprintHooks, SprintService


def sprint_progress(
    request: Request, transaction: RequestTransaction, person: CurrentPerson
) -> SprintProgress:
    """Return the answer to the port that the application was started with."""
    progress: SprintProgress = request.app.state.sprint_progress(
        transaction, person.organization_id
    )
    return progress


def sprint_service(
    request: Request,
    transaction: RequestTransaction,
    person: CurrentPerson,
    now: CurrentTime,
    projects: Projects,
    progress: Annotated[SprintProgress, Depends(sprint_progress)],
) -> SprintService:
    """Give a route the service for this request."""
    hooks = SprintHooks(
        finish_guards=getattr(request.app.state, "sprint_finish_guards", ()),
        timeline_sources=getattr(request.app.state, "timeline_sources", ()),
    )
    return SprintService(transaction, person, now, projects, progress, hooks)


type Sprints = Annotated[SprintService, Depends(sprint_service)]

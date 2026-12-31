"""Gives routes and other areas the services for papers and notes."""

from typing import Annotated

from fastapi import Depends, Request

from research_bridge_server.core.dependencies import CurrentPerson, CurrentTime, RequestTransaction
from research_bridge_server.project_papers.note_service import NoteService
from research_bridge_server.project_papers.service import PaperService
from research_bridge_server.projects.dependencies import Projects
from research_bridge_server.questions.dependencies import Questions


def paper_service(
    request: Request,
    transaction: RequestTransaction,
    person: CurrentPerson,
    now: CurrentTime,
    projects: Projects,
    questions: Questions,
) -> PaperService:
    """Give a route, or another area, the service for this request."""
    guards = request.app.state.paper_delete_guards
    return PaperService(transaction, person, now, projects, questions, guards)


type Papers = Annotated[PaperService, Depends(paper_service)]


def note_service(
    transaction: RequestTransaction,
    person: CurrentPerson,
    now: CurrentTime,
    projects: Projects,
    papers: Papers,
) -> NoteService:
    """Give a route the service for this request."""
    return NoteService(transaction, person, now, projects, papers)


type Notes = Annotated[NoteService, Depends(note_service)]

"""Builds ImportService for requests."""

from typing import Annotated

from fastapi import Depends

from research_bridge_server.core.dependencies import CurrentPerson, CurrentTime, RequestTransaction
from research_bridge_server.epics.dependencies import Epics
from research_bridge_server.github.dependencies import GitHub
from research_bridge_server.imports.service import ImportHooks, ImportService
from research_bridge_server.projects.dependencies import Projects
from research_bridge_server.sprints.dependencies import Sprints
from research_bridge_server.tickets.dependencies import Tickets


def import_hooks(sprints: Sprints, epics: Epics, github: GitHub) -> ImportHooks:
    """Bundle optional sprint, epic and GitHub integrations."""
    return ImportHooks(sprints=sprints, epics=epics, github=github)


def import_service(
    transaction: RequestTransaction,
    person: CurrentPerson,
    now: CurrentTime,
    projects: Projects,
    tickets: Tickets,
    hooks: Annotated[ImportHooks, Depends(import_hooks)],
) -> ImportService:
    """Give a route the ImportService for this request."""
    return ImportService(transaction, person, now, projects, tickets, hooks)


type Imports = Annotated[ImportService, Depends(import_service)]

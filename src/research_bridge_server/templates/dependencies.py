"""Builds TemplateService for requests and MCP tools."""

from datetime import datetime
from typing import Annotated

from fastapi import Depends
from sqlalchemy import Connection

from research_bridge_server.core.dependencies import CurrentPerson, CurrentTime, RequestTransaction
from research_bridge_server.core.identity import Person
from research_bridge_server.projects.dependencies import Projects
from research_bridge_server.projects.service import ProjectService
from research_bridge_server.templates.service import TemplateService


def template_service(
    transaction: RequestTransaction,
    person: CurrentPerson,
    now: CurrentTime,
    projects: Projects,
) -> TemplateService:
    """Give a route the TemplateService for this request."""
    return TemplateService(transaction, person, now, projects)


def build_template_service(
    connection: Connection, person: Person, now: datetime
) -> TemplateService:
    """Factory for MCP tools."""
    return TemplateService(connection, person, now, ProjectService(connection, person, now))


type Templates = Annotated[TemplateService, Depends(template_service)]

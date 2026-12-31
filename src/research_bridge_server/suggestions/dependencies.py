"""Builds the suggestion service, for a request or an MCP call."""

from datetime import datetime
from typing import Annotated

from fastapi import Depends
from sqlalchemy import Connection

from research_bridge_server.agent_connections.models import AgentCaller
from research_bridge_server.agent_tasks.access import TaskAccess, TaskRecords
from research_bridge_server.claims.models import NoRunsProvider
from research_bridge_server.claims.service import ClaimService
from research_bridge_server.core.dependencies import CurrentPerson, CurrentTime, RequestTransaction
from research_bridge_server.project_papers.service import LibraryService
from research_bridge_server.projects.service import ProjectService
from research_bridge_server.research.service import ResearchService
from research_bridge_server.suggestions.repository import SuggestionRepository
from research_bridge_server.suggestions.service import ResearchAreas, SuggestionService
from research_bridge_server.traceability.service import LinkService


def build_suggestions(
    connection: Connection, caller: AgentCaller, now: datetime
) -> SuggestionService:
    """Factory: connect the service with its repository and the research areas."""
    person = caller.person
    projects = ProjectService(connection, person, now)
    records = ResearchService(connection, person, now, projects)
    papers = LibraryService(connection, person, now, projects, records)
    research = ResearchAreas(
        projects=projects,
        records=records,
        papers=papers,
        claims=ClaimService(connection, person, now, projects, papers, NoRunsProvider()),
        links=LinkService(connection, person, now, projects),
    )
    return SuggestionService(
        SuggestionRepository(connection, person.organization_id),
        TaskAccess(TaskRecords.of(connection, person.organization_id), projects, caller),
        research,
        person,
        now,
    )


def suggestion_service(
    transaction: RequestTransaction, person: CurrentPerson, now: CurrentTime
) -> SuggestionService:
    """Give a route the service for this request. A person sees every project."""
    return build_suggestions(transaction, AgentCaller(person), now)


type Suggestions = Annotated[SuggestionService, Depends(suggestion_service)]

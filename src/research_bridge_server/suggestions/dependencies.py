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
from research_bridge_server.core.identity import Person
from research_bridge_server.decisions.service import DecisionService
from research_bridge_server.project_papers.service import PaperService
from research_bridge_server.projects.service import ProjectService
from research_bridge_server.questions.service import QuestionService
from research_bridge_server.suggestions.repository import SuggestionRepository
from research_bridge_server.suggestions.research_areas import ResearchAreas
from research_bridge_server.suggestions.research_context import ResearchContext
from research_bridge_server.suggestions.service import SuggestionService
from research_bridge_server.traceability.service import LinkService


def build_research(connection: Connection, person: Person, now: datetime) -> ResearchAreas:
    """Factory: connect the research services for one transaction."""
    projects = ProjectService(connection, person, now)
    links = LinkService(connection, person, now, projects)
    questions = QuestionService(connection, person, now, projects, links)
    return ResearchAreas(
        projects=projects,
        questions=questions,
        decisions=DecisionService(connection, person, now, projects, questions),
        # Suggestions never delete a paper, so nothing has to guard it here.
        papers=PaperService(connection, person, now, projects, questions, delete_guards=()),
        claims=ClaimService(connection, person, now, projects, questions, NoRunsProvider()),
        links=links,
    )


def build_context(connection: Connection, caller: AgentCaller, now: datetime) -> ResearchContext:
    """Factory: what this agent may read about research."""
    research = build_research(connection, caller.person, now)
    records = TaskRecords.of(connection, caller.person.organization_id)
    return ResearchContext(TaskAccess(records, research.projects, caller), research)


def build_suggestions(
    connection: Connection, caller: AgentCaller, now: datetime
) -> SuggestionService:
    """Factory: connect the service with its repository and the research areas."""
    person = caller.person
    research = build_research(connection, person, now)
    records = TaskRecords.of(connection, person.organization_id)
    return SuggestionService(
        SuggestionRepository(connection, person.organization_id),
        TaskAccess(records, research.projects, caller),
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

"""Gives routes the services for manuscripts, their sections and authors."""

from typing import Annotated

from fastapi import Depends

from research_bridge_server.claims.dependencies import Claims
from research_bridge_server.core.dependencies import CurrentPerson, CurrentTime, RequestTransaction
from research_bridge_server.manuscripts.author_service import AuthorService
from research_bridge_server.manuscripts.deadlines import ManuscriptDeadlines
from research_bridge_server.manuscripts.section_service import SectionService
from research_bridge_server.manuscripts.service import ManuscriptService
from research_bridge_server.projects.dependencies import Milestones, Projects
from research_bridge_server.traceability.dependencies import Links


def manuscript_service(
    transaction: RequestTransaction,
    person: CurrentPerson,
    now: CurrentTime,
    projects: Projects,
    milestones: Milestones,
    claims: Claims,
) -> ManuscriptService:
    """Give a route, or another area, the service for this request."""
    deadlines = ManuscriptDeadlines(projects, milestones)
    return ManuscriptService(transaction, person, now, projects, claims, deadlines)


type Manuscripts = Annotated[ManuscriptService, Depends(manuscript_service)]


def section_service(
    transaction: RequestTransaction,
    person: CurrentPerson,
    manuscripts: Manuscripts,
    claims: Claims,
    links: Links,
) -> SectionService:
    """Give a route the service for this request."""
    return SectionService(transaction, person, manuscripts, claims, links)


def author_service(
    transaction: RequestTransaction, person: CurrentPerson, manuscripts: Manuscripts
) -> AuthorService:
    """Give a route the service for this request."""
    return AuthorService(transaction, person, manuscripts)


type Sections = Annotated[SectionService, Depends(section_service)]
type Authors = Annotated[AuthorService, Depends(author_service)]

"""The research services that suggestions read from and write to."""

from dataclasses import dataclass

from research_bridge_server.claims.service import ClaimService
from research_bridge_server.decisions.service import DecisionService
from research_bridge_server.project_papers.service import PaperService
from research_bridge_server.projects.service import ProjectService
from research_bridge_server.questions.service import QuestionService
from research_bridge_server.traceability.service import LinkService


@dataclass(frozen=True, slots=True)
class ResearchAreas:
    """One request's services, all in the same transaction."""

    projects: ProjectService
    questions: QuestionService
    decisions: DecisionService
    papers: PaperService
    claims: ClaimService
    links: LinkService

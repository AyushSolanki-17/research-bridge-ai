"""The web address of the home page."""

from collections.abc import Sequence
from datetime import date, datetime

from fastapi import APIRouter
from pydantic import BaseModel

from research_bridge_server.agents.routes import Agents
from research_bridge_server.claims.models import Claim
from research_bridge_server.claims.routes import Claims
from research_bridge_server.dependencies import CurrentTime
from research_bridge_server.home.service import HomeItem, HomeService, ItemKind
from research_bridge_server.projects.models import Part
from research_bridge_server.projects.routes import Projects
from research_bridge_server.suggestions.routes import Suggestions
from research_bridge_server.tickets.routes import Tickets

router = APIRouter(prefix="/api/home", tags=["home"])


class ProjectLink(BaseModel):
    """The project of an item."""

    id: str
    short_name: str
    name: str


class HomeItemAnswer(BaseModel):
    """One line. It opens the ticket, or the project when there is no ticket."""

    kind: ItemKind
    project: ProjectLink
    title: str
    text: str
    date: datetime | date
    ticket_id: str | None


class HomeAnswer(BaseModel):
    """The home page."""

    needs_decision: list[HomeItemAnswer]
    blocked: list[HomeItemAnswer]
    due: list[HomeItemAnswer]
    recent: list[HomeItemAnswer]


@router.get("/decisions")
def list_decisions(
    projects: Projects,
    tickets: Tickets,
    agents: Agents,
    suggestions: Suggestions,
    claims: Claims,
    now: CurrentTime,
) -> list[HomeItemAnswer]:
    """Everything waiting for this person, oldest first."""
    questions = agents.list_open_question_notices()
    pending = suggestions.list_pending()
    flagged = _flagged_claims(projects, claims, now)
    home = HomeService(
        projects,
        tickets,
        now.date(),
        agent_questions=questions,
        suggestions=pending,
        flagged_claims=flagged,
    ).show()
    return _answers(home.needs_decision)


@router.get("")
def show_home(
    projects: Projects,
    tickets: Tickets,
    agents: Agents,
    suggestions: Suggestions,
    claims: Claims,
    now: CurrentTime,
) -> HomeAnswer:
    """What needs a decision, is blocked, is due, and changed last."""
    questions = agents.list_open_question_notices()
    pending = suggestions.list_pending()
    flagged = _flagged_claims(projects, claims, now)
    home = HomeService(
        projects,
        tickets,
        now.date(),
        agent_questions=questions,
        suggestions=pending,
        flagged_claims=flagged,
    ).show()
    return HomeAnswer(
        needs_decision=_answers(home.needs_decision),
        blocked=_answers(home.blocked),
        due=_answers(home.due),
        recent=_answers(home.recent),
    )


def _flagged_claims(
    projects: Projects, claims: Claims, now: datetime
) -> list[tuple[Claim, datetime]]:
    result: list[tuple[Claim, datetime]] = []
    for project in projects.list_all():
        if Part.RESEARCH not in project.parts:
            continue
        for claim in claims.list_all(project.id):
            if claim.flags:
                latest = max((p.checked_at for p in claim.proofs), default=now)
                result.append((claim, latest))
    return result


def _answers(items: Sequence[HomeItem]) -> list[HomeItemAnswer]:
    return [
        HomeItemAnswer(
            kind=item.kind,
            project=ProjectLink(
                id=item.project.id, short_name=item.project.short_name, name=item.project.name
            ),
            title=item.title,
            text=item.text,
            date=item.date,
            ticket_id=item.ticket_id,
        )
        for item in items
    ]

"""The web address of the home page."""

from collections.abc import Sequence
from datetime import date, datetime
from typing import Annotated

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from research_bridge_server.agent_tasks.dependencies import TaskQueue
from research_bridge_server.claims.models import Claim, ClaimState
from research_bridge_server.claims.router import Claims
from research_bridge_server.core.dependencies import CurrentTime
from research_bridge_server.projects.models import Part
from research_bridge_server.projects.router import Projects
from research_bridge_server.runs.models import Run
from research_bridge_server.runs.router import Runs
from research_bridge_server.suggestions.dependencies import Suggestions
from research_bridge_server.tickets.dependencies import Tickets
from research_bridge_server.work_summary.service import HomeItem, HomeService, ItemKind, Waiting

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


def waiting_for_person(
    projects: Projects,
    queue: TaskQueue,
    suggestions: Suggestions,
    claims: Claims,
    runs: Runs,
    now: CurrentTime,
) -> Waiting:
    """Collect what agents, claims and runs have waiting."""
    return Waiting(
        agent_questions=queue.list_open_questions(),
        suggestions=suggestions.list_pending(),
        flagged_claims=_flagged_claims(projects, claims, now),
        quiet_runs=_quiet_runs(projects, runs),
    )


type WaitingItems = Annotated[Waiting, Depends(waiting_for_person)]


@router.get("/decisions")
def list_decisions(
    projects: Projects, tickets: Tickets, waiting: WaitingItems, now: CurrentTime
) -> list[HomeItemAnswer]:
    """Everything waiting for this person, oldest first."""
    home = HomeService(projects, tickets, now.date(), waiting).show()
    return _answers(home.needs_decision)


@router.get("")
def show_home(
    projects: Projects, tickets: Tickets, waiting: WaitingItems, now: CurrentTime
) -> HomeAnswer:
    """What needs a decision, is blocked, is due, and changed last."""
    home = HomeService(projects, tickets, now.date(), waiting).show()
    return HomeAnswer(
        needs_decision=_answers(home.needs_decision),
        blocked=_answers(home.blocked),
        due=_answers(home.due),
        recent=_answers(home.recent),
    )


def _quiet_runs(projects: Projects, runs: Runs) -> Sequence[Run]:
    return runs.list_quiet([project.id for project in projects.list_all()])


def _flagged_claims(
    projects: Projects, claims: Claims, now: datetime
) -> list[tuple[Claim, datetime]]:
    result: list[tuple[Claim, datetime]] = []
    for project in projects.list_all():
        if Part.RESEARCH not in project.parts:
            continue
        for claim in claims.list_all(project.id):
            if claim.flags and claim.state is not ClaimState.WITHDRAWN:
                result.append((claim, claim.created_at or now))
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

"""The web address of the home page."""

from collections.abc import Sequence
from datetime import date, datetime

from fastapi import APIRouter
from pydantic import BaseModel

from research_bridge.workspace.dependencies import CurrentTime
from research_bridge.workspace.home.service import HomeItem, HomeService, ItemKind
from research_bridge.workspace.projects.routes import Projects
from research_bridge.workspace.tickets.routes import Tickets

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


@router.get("")
def show_home(projects: Projects, tickets: Tickets, now: CurrentTime) -> HomeAnswer:
    """What needs a decision, is blocked, is due, and changed last."""
    home = HomeService(projects, tickets, now.date()).show()
    return HomeAnswer(
        needs_decision=_answers(home.needs_decision),
        blocked=_answers(home.blocked),
        due=_answers(home.due),
        recent=_answers(home.recent),
    )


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

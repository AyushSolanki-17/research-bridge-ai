"""The web addresses of epics."""

from typing import Annotated

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from research_bridge_server.core.dependencies import CurrentPerson, CurrentTime, RequestTransaction
from research_bridge_server.epics.models import Epic, EpicState
from research_bridge_server.epics.schemas import EpicChanges, NewEpic
from research_bridge_server.epics.service import EpicService
from research_bridge_server.projects.router import Projects

router = APIRouter(prefix="/api", tags=["epics"])


class EpicTicketAnswer(BaseModel):
    """Short view of a ticket in an epic."""

    id: str
    key: str
    title: str
    state: str


class SprintGroupAnswer(BaseModel):
    """Tickets grouped by sprint."""

    sprint_id: str | None
    sprint_title: str
    tickets: list[EpicTicketAnswer]


class OutcomeItemAnswer(BaseModel):
    """One outcome linked to a ticket in an epic."""

    id: str
    title: str
    state: str | None


class EpicAnswer(BaseModel):
    """An epic as the web app shows it."""

    id: str
    number: str
    title: str
    goal: str
    done_when: str
    stop_when: str
    state: EpicState
    stopped_reason: str | None
    tickets_by_sprint: list[SprintGroupAnswer]
    outcomes: dict[str, list[OutcomeItemAnswer]]
    version: int

    @classmethod
    def of(cls, epic: Epic) -> "EpicAnswer":
        """Build the answer for an epic."""
        return cls(
            id=epic.id,
            number=epic.number,
            title=epic.title,
            goal=epic.goal,
            done_when=epic.done_when,
            stop_when=epic.stop_when,
            state=epic.state,
            stopped_reason=epic.stopped_reason,
            tickets_by_sprint=[
                SprintGroupAnswer(
                    sprint_id=group.sprint_id,
                    sprint_title=group.sprint_title,
                    tickets=[
                        EpicTicketAnswer(id=t.id, key=t.key, title=t.title, state=t.state)
                        for t in group.tickets
                    ],
                )
                for group in epic.tickets_by_sprint
            ],
            outcomes={
                kind: [OutcomeItemAnswer(id=i.id, title=i.title, state=i.state) for i in items]
                for kind, items in epic.outcomes.items()
            },
            version=epic.version,
        )


def epic_service(
    transaction: RequestTransaction,
    person: CurrentPerson,
    now: CurrentTime,
    projects: Projects,
) -> EpicService:
    """Give a route, or another area, the service for this request."""
    return EpicService(transaction, person, now, projects)


type Epics = Annotated[EpicService, Depends(epic_service)]


@router.get("/projects/{project_id}/epics")
def list_epics(project_id: str, epics: Epics) -> list[EpicAnswer]:
    """Every epic of a project, newest first. Empty when epics are turned off."""
    return [EpicAnswer.of(item) for item in epics.list_all(project_id)]


@router.post("/projects/{project_id}/epics", status_code=201)
def create_epic(project_id: str, new: NewEpic, epics: Epics) -> EpicAnswer:
    """Add an epic to a project."""
    return EpicAnswer.of(epics.create(project_id, new))


@router.get("/epics/{epic_id}")
def show_epic(epic_id: str, epics: Epics) -> EpicAnswer:
    """One epic with its tickets grouped by sprint and linked outcomes."""
    return EpicAnswer.of(epics.find(epic_id))


@router.patch("/epics/{epic_id}")
def change_epic(epic_id: str, changes: EpicChanges, epics: Epics) -> EpicAnswer:
    """Change only the fields that are sent."""
    return EpicAnswer.of(epics.change(epic_id, changes))

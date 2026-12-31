"""The web addresses of sprints."""

from typing import Annotated

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from research_bridge.workspace.dependencies import CurrentPerson, CurrentTime, RequestTransaction
from research_bridge.workspace.projects.routes import Projects
from research_bridge.workspace.tickets.inputs import NewSprint, SprintChanges
from research_bridge.workspace.tickets.sprint_service import SprintService
from research_bridge.workspace.tickets.sprints import SprintOutlook, SprintStatus

router = APIRouter(prefix="/api", tags=["sprints"])


class SprintAnswer(BaseModel):
    """A sprint as the web app shows it."""

    id: str
    title: str
    goal: str
    order: int
    status: SprintStatus
    waiting_for: list[str]
    needs: list[str]
    column: int
    ticket_count: int
    done_count: int

    @classmethod
    def of(cls, outlook: SprintOutlook) -> "SprintAnswer":
        """Build the answer."""
        return cls(
            id=outlook.sprint.id,
            title=outlook.sprint.title,
            goal=outlook.sprint.goal,
            order=outlook.sprint.order,
            status=outlook.status,
            waiting_for=list(outlook.waiting_for),
            needs=list(outlook.needs),
            column=outlook.column,
            ticket_count=outlook.ticket_count,
            done_count=outlook.done_count,
        )


def sprint_service(
    transaction: RequestTransaction, person: CurrentPerson, now: CurrentTime, projects: Projects
) -> SprintService:
    """Give a route the service for this request."""
    return SprintService(transaction, person, now, projects)


type Sprints = Annotated[SprintService, Depends(sprint_service)]


@router.get("/projects/{project_id}/sprints")
def list_sprints(project_id: str, sprints: Sprints) -> list[SprintAnswer]:
    """Every sprint of a project, in order."""
    return [SprintAnswer.of(outlook) for outlook in sprints.find_all(project_id)]


@router.post("/projects/{project_id}/sprints", status_code=201)
def create_sprint(project_id: str, new: NewSprint, sprints: Sprints) -> SprintAnswer:
    """Add a sprint after the others."""
    return SprintAnswer.of(sprints.create(project_id, new))


@router.get("/sprints/{sprint_id}")
def show_sprint(sprint_id: str, sprints: Sprints) -> SprintAnswer:
    """One sprint. Its tickets are at `/projects/{id}/tickets?sprint=`."""
    return SprintAnswer.of(sprints.find(sprint_id))


@router.patch("/sprints/{sprint_id}")
def change_sprint(sprint_id: str, changes: SprintChanges, sprints: Sprints) -> SprintAnswer:
    """Change only the fields that are sent."""
    return SprintAnswer.of(sprints.change(sprint_id, changes))

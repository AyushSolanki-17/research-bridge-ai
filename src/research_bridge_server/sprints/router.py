"""The web addresses of sprints."""

from fastapi import APIRouter

from research_bridge_server.sprints.dependencies import Sprints
from research_bridge_server.sprints.schemas import (
    CreateSprintRequest,
    FinishSprintRequest,
    SprintResponse,
    TimelineEntryResponse,
    UpdateSprintRequest,
)

router = APIRouter(prefix="/api", tags=["sprints"])


@router.get("/projects/{project_id}/sprints")
def list_sprints(project_id: str, sprints: Sprints) -> list[SprintResponse]:
    """Every sprint of a project, in order."""
    return [SprintResponse.of(outlook) for outlook in sprints.find_all(project_id)]


@router.post("/projects/{project_id}/sprints", status_code=201)
def create_sprint(project_id: str, new: CreateSprintRequest, sprints: Sprints) -> SprintResponse:
    """Add a sprint after the others."""
    return SprintResponse.of(sprints.create(project_id, new))


@router.get("/sprints/{sprint_id}")
def show_sprint(sprint_id: str, sprints: Sprints) -> SprintResponse:
    """One sprint. Its tickets are at `/projects/{id}/tickets?sprint=`."""
    return SprintResponse.of(sprints.find(sprint_id))


@router.patch("/sprints/{sprint_id}")
def change_sprint(sprint_id: str, changes: UpdateSprintRequest, sprints: Sprints) -> SprintResponse:
    """Change only the fields that are sent."""
    return SprintResponse.of(sprints.change(sprint_id, changes))


@router.post("/sprints/{sprint_id}/start")
def start_sprint(sprint_id: str, sprints: Sprints) -> SprintResponse:
    """Start a sprint and fix its pull-request parts."""
    return SprintResponse.of(sprints.start(sprint_id))


@router.post("/sprints/{sprint_id}/finish")
def finish_sprint(sprint_id: str, request: FinishSprintRequest, sprints: Sprints) -> SprintResponse:
    """Finish a sprint and move unfinished tickets to another sprint or backlog."""
    return SprintResponse.of(sprints.finish(sprint_id, request))


@router.get("/projects/{project_id}/timeline")
def project_timeline(project_id: str, sprints: Sprints) -> list[TimelineEntryResponse]:
    """Return dated sprints, milestones and paper deadlines in order of date."""
    return [TimelineEntryResponse.of(entry) for entry in sprints.timeline(project_id)]

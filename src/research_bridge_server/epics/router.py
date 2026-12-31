"""The web addresses of epics."""

from fastapi import APIRouter

from research_bridge_server.epics.dependencies import Epics
from research_bridge_server.epics.schemas import (
    CreateEpicRequest,
    EpicResponse,
    UpdateEpicRequest,
)

router = APIRouter(prefix="/api", tags=["epics"])


@router.get("/projects/{project_id}/epics")
def list_epics(project_id: str, epics: Epics) -> list[EpicResponse]:
    """Every epic of a project, newest first. Empty when epics are turned off."""
    return [EpicResponse.of(item) for item in epics.list_all(project_id)]


@router.post("/projects/{project_id}/epics", status_code=201)
def create_epic(project_id: str, new: CreateEpicRequest, epics: Epics) -> EpicResponse:
    """Add an epic to a project."""
    return EpicResponse.of(epics.create(project_id, new))


@router.get("/epics/{epic_id}")
def show_epic(epic_id: str, epics: Epics) -> EpicResponse:
    """One epic with its tickets grouped by sprint and linked outcomes."""
    return EpicResponse.of(epics.find(epic_id))


@router.patch("/epics/{epic_id}")
def change_epic(epic_id: str, changes: UpdateEpicRequest, epics: Epics) -> EpicResponse:
    """Change only the fields that are sent."""
    return EpicResponse.of(epics.change(epic_id, changes))

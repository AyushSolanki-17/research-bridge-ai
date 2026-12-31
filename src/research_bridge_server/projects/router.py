"""The web addresses of projects."""

from fastapi import APIRouter

from research_bridge_server.core.dependencies import CurrentTime
from research_bridge_server.projects.dependencies import Milestones, Projects
from research_bridge_server.projects.models import (
    ProjectState,
)
from research_bridge_server.projects.schemas import (
    CreateMilestoneRequest,
    CreateProjectRequest,
    DeleteProjectRequest,
    ProjectResponse,
    UpdateMilestoneRequest,
    UpdateProjectRequest,
)

router = APIRouter(prefix="/api/projects", tags=["projects"])


@router.get("")
def list_projects(
    projects: Projects, now: CurrentTime, state: ProjectState = ProjectState.ACTIVE
) -> list[ProjectResponse]:
    """Every project in the given state, by name."""
    return [ProjectResponse.of(project, now) for project in projects.list_all(state)]


@router.post("", status_code=201)
def create_project(
    new: CreateProjectRequest, projects: Projects, now: CurrentTime
) -> ProjectResponse:
    """Add a project."""
    return ProjectResponse.of(projects.create(new), now)


@router.get("/{project_id}")
def show_project(project_id: str, projects: Projects, now: CurrentTime) -> ProjectResponse:
    """One project."""
    return ProjectResponse.of(projects.find(project_id), now)


@router.patch("/{project_id}")
def change_project(
    project_id: str, changes: UpdateProjectRequest, projects: Projects, now: CurrentTime
) -> ProjectResponse:
    """Change only the fields that are sent."""
    return ProjectResponse.of(projects.change(project_id, changes), now)


@router.post("/{project_id}/archive")
def archive_project(project_id: str, projects: Projects, now: CurrentTime) -> ProjectResponse:
    """Archive a project so it is hidden from lists and read-only."""
    return ProjectResponse.of(projects.archive(project_id), now)


@router.post("/{project_id}/unarchive")
def unarchive_project(project_id: str, projects: Projects, now: CurrentTime) -> ProjectResponse:
    """Bring an archived project back to active."""
    return ProjectResponse.of(projects.unarchive(project_id), now)


@router.delete("/{project_id}")
def delete_project(
    project_id: str, body: DeleteProjectRequest, projects: Projects, now: CurrentTime
) -> ProjectResponse:
    """Soft-delete a project after confirming its short name. Restorable for 30 days."""
    return ProjectResponse.of(projects.delete(project_id, body["short_name"]), now)


@router.post("/{project_id}/restore")
def restore_project(project_id: str, projects: Projects, now: CurrentTime) -> ProjectResponse:
    """Restore a soft-deleted project within 30 days."""
    return ProjectResponse.of(projects.restore(project_id), now)


@router.post("/{project_id}/milestones", status_code=201)
def add_milestone(
    project_id: str, new: CreateMilestoneRequest, milestones: Milestones, now: CurrentTime
) -> ProjectResponse:
    """Add a milestone. The answer is the project, because its next deadline can change."""
    return ProjectResponse.of(milestones.add(project_id, new), now)


@router.patch("/{project_id}/milestones/{milestone_id}")
def change_milestone(
    project_id: str,
    milestone_id: str,
    changes: UpdateMilestoneRequest,
    milestones: Milestones,
    now: CurrentTime,
) -> ProjectResponse:
    """Change only the fields that are sent. The answer is the project."""
    return ProjectResponse.of(milestones.change(project_id, milestone_id, changes), now)


@router.delete("/{project_id}/milestones/{milestone_id}")
def delete_milestone(
    project_id: str, milestone_id: str, milestones: Milestones, now: CurrentTime
) -> ProjectResponse:
    """Remove a milestone. The answer is the project."""
    return ProjectResponse.of(milestones.delete(project_id, milestone_id), now)

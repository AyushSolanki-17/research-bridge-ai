"""The web addresses of projects."""

from datetime import date, datetime
from typing import Annotated

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from research_bridge_server.core.dependencies import CurrentPerson, CurrentTime, RequestTransaction
from research_bridge_server.projects.models import (
    Milestone,
    Part,
    Project,
    ProjectKind,
    ProjectState,
)
from research_bridge_server.projects.schemas import (
    DeleteProject,
    MilestoneChanges,
    NewMilestone,
    NewProject,
    ProjectChanges,
)
from research_bridge_server.projects.service import ProjectService

router = APIRouter(prefix="/api/projects", tags=["projects"])


class MilestoneAnswer(BaseModel):
    """A milestone as the web app shows it."""

    id: str
    name: str
    due_on: date | None
    done_at: datetime | None
    is_overdue: bool

    @classmethod
    def of(cls, milestone: Milestone, today: date) -> "MilestoneAnswer":
        """Build the answer. The day decides what is overdue."""
        return cls(
            id=milestone.id,
            name=milestone.name,
            due_on=milestone.due_on,
            done_at=milestone.done_at,
            is_overdue=milestone.is_overdue(today),
        )


class ProjectAnswer(BaseModel):
    """A project as the web app shows it."""

    id: str
    name: str
    short_name: str
    goal: str
    kind: ProjectKind
    parts: list[Part]
    uses_epics: bool
    state: ProjectState
    archived_at: datetime | None
    deleted_at: datetime | None
    milestones: list[MilestoneAnswer]
    next_deadline: MilestoneAnswer | None

    @classmethod
    def of(cls, project: Project, now: datetime) -> "ProjectAnswer":
        """Build the answer."""
        today = now.date()
        deadline = project.next_deadline
        return cls(
            id=project.id,
            name=project.name,
            short_name=project.short_name,
            goal=project.goal,
            kind=project.kind,
            parts=list(project.parts),
            uses_epics=project.uses_epics,
            state=project.state,
            archived_at=project.archived_at,
            deleted_at=project.deleted_at,
            milestones=[MilestoneAnswer.of(entry, today) for entry in project.milestones],
            next_deadline=MilestoneAnswer.of(deadline, today) if deadline else None,
        )


def project_service(
    transaction: RequestTransaction, person: CurrentPerson, now: CurrentTime
) -> ProjectService:
    """Give a route, or another area, the service for this request."""
    return ProjectService(transaction, person, now)


type Projects = Annotated[ProjectService, Depends(project_service)]


@router.get("")
def list_projects(
    projects: Projects, now: CurrentTime, state: ProjectState = ProjectState.ACTIVE
) -> list[ProjectAnswer]:
    """Every project in the given state, by name."""
    return [ProjectAnswer.of(project, now) for project in projects.list_all(state)]


@router.post("", status_code=201)
def create_project(new: NewProject, projects: Projects, now: CurrentTime) -> ProjectAnswer:
    """Add a project."""
    return ProjectAnswer.of(projects.create(new), now)


@router.get("/{project_id}")
def show_project(project_id: str, projects: Projects, now: CurrentTime) -> ProjectAnswer:
    """One project."""
    return ProjectAnswer.of(projects.find(project_id), now)


@router.patch("/{project_id}")
def change_project(
    project_id: str, changes: ProjectChanges, projects: Projects, now: CurrentTime
) -> ProjectAnswer:
    """Change only the fields that are sent."""
    return ProjectAnswer.of(projects.change(project_id, changes), now)


@router.post("/{project_id}/archive")
def archive_project(project_id: str, projects: Projects, now: CurrentTime) -> ProjectAnswer:
    """Archive a project so it is hidden from lists and read-only."""
    return ProjectAnswer.of(projects.archive(project_id), now)


@router.post("/{project_id}/unarchive")
def unarchive_project(project_id: str, projects: Projects, now: CurrentTime) -> ProjectAnswer:
    """Bring an archived project back to active."""
    return ProjectAnswer.of(projects.unarchive(project_id), now)


@router.delete("/{project_id}")
def delete_project(
    project_id: str, body: DeleteProject, projects: Projects, now: CurrentTime
) -> ProjectAnswer:
    """Soft-delete a project after confirming its short name. Restorable for 30 days."""
    return ProjectAnswer.of(projects.delete(project_id, body["short_name"]), now)


@router.post("/{project_id}/restore")
def restore_project(project_id: str, projects: Projects, now: CurrentTime) -> ProjectAnswer:
    """Restore a soft-deleted project within 30 days."""
    return ProjectAnswer.of(projects.restore(project_id), now)


@router.post("/{project_id}/milestones", status_code=201)
def add_milestone(
    project_id: str, new: NewMilestone, projects: Projects, now: CurrentTime
) -> ProjectAnswer:
    """Add a milestone. The answer is the project, because its next deadline can change."""
    return ProjectAnswer.of(projects.add_milestone(project_id, new), now)


@router.patch("/{project_id}/milestones/{milestone_id}")
def change_milestone(
    project_id: str,
    milestone_id: str,
    changes: MilestoneChanges,
    projects: Projects,
    now: CurrentTime,
) -> ProjectAnswer:
    """Change only the fields that are sent. The answer is the project."""
    return ProjectAnswer.of(projects.change_milestone(project_id, milestone_id, changes), now)


@router.delete("/{project_id}/milestones/{milestone_id}")
def delete_milestone(
    project_id: str, milestone_id: str, projects: Projects, now: CurrentTime
) -> ProjectAnswer:
    """Remove a milestone. The answer is the project."""
    return ProjectAnswer.of(projects.delete_milestone(project_id, milestone_id), now)

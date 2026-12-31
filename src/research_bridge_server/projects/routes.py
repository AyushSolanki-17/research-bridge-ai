"""The web addresses of projects."""

from datetime import date, datetime
from typing import Annotated

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from research_bridge_server.dependencies import CurrentPerson, CurrentTime, RequestTransaction
from research_bridge_server.projects.inputs import (
    MilestoneChanges,
    NewMilestone,
    NewProject,
    ProjectChanges,
)
from research_bridge_server.projects.models import Milestone, Part, Project, ProjectKind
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
def list_projects(projects: Projects, now: CurrentTime) -> list[ProjectAnswer]:
    """Every project, by name."""
    return [ProjectAnswer.of(project, now) for project in projects.list_all()]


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

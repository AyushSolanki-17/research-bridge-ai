"""Requests and responses of projects."""

from datetime import date, datetime
from typing import Annotated, NotRequired, TypedDict

from pydantic import BaseModel, StringConstraints, with_config

from research_bridge_server.core.schemas import STRICT, Name, RequiredText
from research_bridge_server.projects.models import (
    Milestone,
    Part,
    Project,
    ProjectKind,
    ProjectState,
)

type ShortName = Annotated[str, StringConstraints(pattern=r"^[A-Z]{2,5}$")]
"""Starts the ticket numbers, such as LAB-15. It never changes, because people quote them."""


@with_config(STRICT)
class CreateProjectRequest(TypedDict):
    """Everything a project needs from the start."""

    name: Name
    short_name: ShortName
    goal: RequiredText
    kind: ProjectKind


@with_config(STRICT)
class UpdateProjectRequest(TypedDict, total=False):
    """Only the fields to change."""

    name: Name
    goal: RequiredText
    kind: ProjectKind
    uses_epics: bool


@with_config(STRICT)
class CreateMilestoneRequest(TypedDict):
    """A milestone, with or without a date."""

    name: Name
    due_on: NotRequired[date | None]


@with_config(STRICT)
class UpdateMilestoneRequest(TypedDict, total=False):
    """Only the fields to change. `due_on: null` removes the date."""

    name: Name
    due_on: date | None
    done: bool


@with_config(STRICT)
class DeleteProjectRequest(TypedDict):
    """Confirm deletion by typing the project's short name."""

    short_name: RequiredText


class MilestoneResponse(BaseModel):
    """A milestone as a caller gets it."""

    id: str
    name: str
    due_on: date | None
    done_at: datetime | None
    is_overdue: bool

    @classmethod
    def of(cls, milestone: Milestone, today: date) -> "MilestoneResponse":
        """Build the answer. The day decides what is overdue."""
        return cls(
            id=milestone.id,
            name=milestone.name,
            due_on=milestone.due_on,
            done_at=milestone.done_at,
            is_overdue=milestone.is_overdue(today),
        )


class ProjectResponse(BaseModel):
    """A project as a caller gets it."""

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
    milestones: list[MilestoneResponse]
    next_deadline: MilestoneResponse | None

    @classmethod
    def of(cls, project: Project, now: datetime) -> "ProjectResponse":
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
            milestones=[MilestoneResponse.of(entry, today) for entry in project.milestones],
            next_deadline=MilestoneResponse.of(deadline, today) if deadline else None,
        )

"""Requests and responses of sprints."""

import datetime
from typing import Annotated, NotRequired, TypedDict

from pydantic import BaseModel, Field, with_config

from research_bridge_server.core.schemas import STRICT, Name, OptionalText
from research_bridge_server.sprints.models import (
    SprintOutlook,
    SprintPlanState,
    SprintStatus,
    TimelineEntry,
)


@with_config(STRICT)
class CreateSprintRequest(TypedDict):
    """A sprint is added after the others."""

    title: Name
    goal: NotRequired[OptionalText]
    start_date: NotRequired[datetime.date | None]
    end_date: NotRequired[datetime.date | None]


@with_config(STRICT)
class UpdateSprintRequest(TypedDict, total=False):
    """Only the fields to change. `order` moves the others along."""

    title: Name
    goal: OptionalText
    order: Annotated[int, Field(ge=1)]
    start_date: datetime.date | None
    end_date: datetime.date | None


@with_config(STRICT)
class FinishSprintRequest(TypedDict):
    """Where unfinished tickets go when a sprint finishes: another sprint ID or 'backlog'."""

    move_unfinished_to: str


class SprintPartResponse(BaseModel):
    """One fixed pull-request part of a sprint."""

    number: int
    ticket_ids: list[str]


class StateCountsResponse(BaseModel):
    """Ticket counts for each column."""

    todo: int
    in_progress: int
    review: int
    done: int


class SprintResponse(BaseModel):
    """A sprint as a caller gets it."""

    id: str
    title: str
    goal: str
    order: int
    status: SprintStatus
    plan_state: SprintPlanState
    start_date: datetime.date | None
    end_date: datetime.date | None
    started_at: datetime.datetime | None
    finished_at: datetime.datetime | None
    waiting_for: list[str]
    needs: list[str]
    column: int
    ticket_count: int
    done_count: int
    counts: StateCountsResponse
    parts: list[SprintPartResponse]

    @classmethod
    def of(cls, outlook: SprintOutlook) -> "SprintResponse":
        """Build the answer."""
        sprint = outlook.sprint
        return cls(
            id=sprint.id,
            title=sprint.title,
            goal=sprint.goal,
            order=sprint.order,
            status=outlook.status,
            plan_state=sprint.plan_state,
            start_date=sprint.start_date,
            end_date=sprint.end_date,
            started_at=sprint.started_at,
            finished_at=sprint.finished_at,
            waiting_for=list(outlook.waiting_for),
            needs=list(outlook.needs),
            column=outlook.column,
            ticket_count=outlook.ticket_count,
            done_count=outlook.done_count,
            counts=StateCountsResponse(
                todo=outlook.counts.todo,
                in_progress=outlook.counts.in_progress,
                review=outlook.counts.review,
                done=outlook.counts.done,
            ),
            parts=[
                SprintPartResponse(number=part.number, ticket_ids=list(part.ticket_ids))
                for part in sprint.parts
            ],
        )


class TimelineEntryResponse(BaseModel):
    """One item on a project timeline."""

    kind: str
    id: str
    title: str
    date: datetime.date
    end_date: datetime.date | None
    status: str

    @classmethod
    def of(cls, entry: TimelineEntry) -> "TimelineEntryResponse":
        """Build the answer."""
        return cls(
            kind=entry.kind,
            id=entry.id,
            title=entry.title,
            date=entry.date,
            end_date=entry.end_date,
            status=entry.status,
        )

"""Requests and responses of sprints."""

from typing import Annotated, NotRequired, TypedDict

from pydantic import BaseModel, Field, with_config

from research_bridge_server.core.schemas import STRICT, Name, OptionalText
from research_bridge_server.sprints.models import SprintOutlook, SprintStatus


@with_config(STRICT)
class CreateSprintRequest(TypedDict):
    """A sprint is added after the others."""

    title: Name
    goal: NotRequired[OptionalText]


@with_config(STRICT)
class UpdateSprintRequest(TypedDict, total=False):
    """Only the fields to change. `order` moves the others along."""

    title: Name
    goal: OptionalText
    order: Annotated[int, Field(ge=1)]


class SprintResponse(BaseModel):
    """A sprint as a caller gets it."""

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
    def of(cls, outlook: SprintOutlook) -> "SprintResponse":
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

"""Requests and responses of epics."""

from typing import NotRequired, TypedDict

from pydantic import BaseModel, with_config

from research_bridge_server.core.schemas import STRICT, Name, OptionalText, RequiredText
from research_bridge_server.epics.models import Epic, EpicState


@with_config(STRICT)
class CreateEpicRequest(TypedDict):
    """A new epic in a project."""

    title: Name
    goal: NotRequired[OptionalText]
    done_when: NotRequired[OptionalText]
    stop_when: NotRequired[OptionalText]


@with_config(STRICT)
class UpdateEpicRequest(TypedDict, total=False):
    """Only the fields to change on an epic, with its current version."""

    title: Name
    goal: OptionalText
    done_when: OptionalText
    stop_when: OptionalText
    stopped: bool
    stopped_reason: RequiredText | None
    version: int


class EpicTicketResponse(BaseModel):
    """Short view of a ticket in an epic."""

    id: str
    key: str
    title: str
    state: str


class SprintGroupResponse(BaseModel):
    """Tickets grouped by sprint."""

    sprint_id: str | None
    sprint_title: str
    tickets: list[EpicTicketResponse]


class OutcomeItemResponse(BaseModel):
    """One outcome linked to a ticket in an epic."""

    id: str
    title: str
    state: str | None


class EpicResponse(BaseModel):
    """An epic as a caller gets it."""

    id: str
    number: str
    title: str
    goal: str
    done_when: str
    stop_when: str
    state: EpicState
    stopped_reason: str | None
    tickets_by_sprint: list[SprintGroupResponse]
    outcomes: dict[str, list[OutcomeItemResponse]]
    version: int

    @classmethod
    def of(cls, epic: Epic) -> "EpicResponse":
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
                SprintGroupResponse(
                    sprint_id=group.sprint_id,
                    sprint_title=group.sprint_title,
                    tickets=[
                        EpicTicketResponse(id=t.id, key=t.key, title=t.title, state=t.state)
                        for t in group.tickets
                    ],
                )
                for group in epic.tickets_by_sprint
            ],
            outcomes={
                kind: [OutcomeItemResponse(id=i.id, title=i.title, state=i.state) for i in items]
                for kind, items in epic.outcomes.items()
            },
            version=epic.version,
        )

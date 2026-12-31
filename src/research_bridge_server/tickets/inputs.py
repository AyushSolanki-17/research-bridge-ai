"""What a person or program sends about tickets and sprints.

A field that may be left out is absent from the dictionary, which is different from `None`.
"""

from typing import Annotated, NotRequired, Required, TypedDict

from pydantic import Field, StringConstraints, with_config

from research_bridge_server.inputs import STRICT, Name, OptionalText, RequiredText
from research_bridge_server.tickets.models import Priority, Side, TicketState

_DESCRIPTION_LENGTH = 20_000
_MOST_CHECKS = 50
_MOST_NEEDS = 100

type Description = Annotated[
    str, StringConstraints(strip_whitespace=True, max_length=_DESCRIPTION_LENGTH)
]
type Checks = Annotated[list[Name], Field(max_length=_MOST_CHECKS)]
"""How a person sees that the work is finished."""
type Needs = Annotated[list[str], Field(max_length=_MOST_NEEDS)]
"""IDs of tickets."""


@with_config(STRICT)
class NewTicket(TypedDict):
    """Only a title and a side are needed to write an idea down."""

    title: Name
    side: Side
    description: NotRequired[Description]
    checks: NotRequired[Checks]
    priority: NotRequired[Priority]
    reason: NotRequired[OptionalText]
    needs: NotRequired[Needs]
    parent_id: NotRequired[str | None]
    sprint_id: NotRequired[str | None]


@with_config(STRICT)
class TicketChanges(TypedDict, total=False):
    """The version that the person saw, and only the fields to change."""

    version: Required[int]
    title: Name
    side: Side
    description: Description
    checks: Checks
    priority: Priority
    reason: OptionalText
    needs: Needs
    parent_id: str | None
    sprint_id: str | None
    epic_id: str | None


@with_config(STRICT)
class Move(TypedDict):
    """Where a ticket goes. The same state only changes its place in the column."""

    to: TicketState
    version: int
    before: NotRequired[str | None]
    """The ID of the ticket that comes after it. Without one, it goes to the end."""


@with_config(STRICT)
class NewBlock(TypedDict):
    """Why a ticket cannot go on."""

    note: RequiredText
    version: int


@with_config(STRICT)
class NewSprint(TypedDict):
    """A sprint is added after the others."""

    title: Name
    goal: NotRequired[OptionalText]


@with_config(STRICT)
class SprintChanges(TypedDict, total=False):
    """Only the fields to change. `order` moves the others along."""

    title: Name
    goal: OptionalText
    order: Annotated[int, Field(ge=1)]

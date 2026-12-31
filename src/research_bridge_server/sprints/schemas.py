"""What a person or program sends about sprints."""

from typing import Annotated, NotRequired, TypedDict

from pydantic import Field, with_config

from research_bridge_server.core.schemas import STRICT, Name, OptionalText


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

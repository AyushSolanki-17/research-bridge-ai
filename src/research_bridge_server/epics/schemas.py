"""What a person or program sends to add or change an epic."""

from typing import NotRequired, TypedDict

from pydantic import with_config

from research_bridge_server.core.schemas import STRICT, Name, OptionalText, RequiredText


@with_config(STRICT)
class NewEpic(TypedDict):
    """A new epic in a project."""

    title: Name
    goal: NotRequired[OptionalText]
    done_when: NotRequired[OptionalText]
    stop_when: NotRequired[OptionalText]


@with_config(STRICT)
class EpicChanges(TypedDict, total=False):
    """Only the fields to change on an epic, with its current version."""

    title: Name
    goal: OptionalText
    done_when: OptionalText
    stop_when: OptionalText
    stopped: bool
    stopped_reason: RequiredText | None
    version: int

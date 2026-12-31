"""What a person or program sends to add or change decisions."""

from typing import NotRequired, TypedDict

from pydantic import with_config

from research_bridge_server.core.schemas import STRICT, RequiredText


@with_config(STRICT)
class RefusedOptionInput(TypedDict):
    """One refused option and why it was refused."""

    option: RequiredText
    why: RequiredText


@with_config(STRICT)
class NewDecision(TypedDict):
    """A new decision or a replacement for an earlier decision."""

    question_id: NotRequired[RequiredText | None]
    text: RequiredText
    reason: RequiredText
    refused: NotRequired[list[RefusedOptionInput]]

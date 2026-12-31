"""What a person or program sends to add or change research questions."""

from typing import NotRequired, TypedDict

from pydantic import with_config

from research_bridge_server.core.schemas import STRICT, OptionalText, RequiredText
from research_bridge_server.questions.models import QuestionState


@with_config(STRICT)
class NewQuestion(TypedDict):
    """A new research question."""

    text: RequiredText
    scope: NotRequired[OptionalText]
    field: NotRequired[OptionalText]
    expected_output: NotRequired[OptionalText]
    assumptions: NotRequired[OptionalText]


@with_config(STRICT)
class QuestionChanges(TypedDict, total=False):
    """Only the fields to change on a research question, with its current version."""

    text: RequiredText
    state: QuestionState
    scope: OptionalText
    field: OptionalText
    expected_output: OptionalText
    assumptions: OptionalText
    answer: RequiredText | None
    dropped_because: RequiredText | None
    version: int

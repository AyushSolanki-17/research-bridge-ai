"""What a person or program sends to add or change research records."""

from typing import NotRequired, TypedDict

from pydantic import with_config

from research_bridge_server.core.schemas import STRICT, OptionalText, RequiredText
from research_bridge_server.research.models import HypothesisState, QuestionState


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


@with_config(STRICT)
class NewHypothesis(TypedDict):
    """A new hypothesis tied to a research question."""

    question_id: RequiredText
    text: RequiredText


@with_config(STRICT)
class HypothesisChanges(TypedDict, total=False):
    """Only the fields to change on a hypothesis, with its current version."""

    text: RequiredText
    state: HypothesisState
    version: int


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

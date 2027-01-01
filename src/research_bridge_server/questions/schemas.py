"""Requests and responses of questions."""

from typing import Annotated, NotRequired, TypedDict

from pydantic import BaseModel, Field, with_config

from research_bridge_server.core.schemas import STRICT, OptionalText, RequiredText
from research_bridge_server.questions.models import Question, QuestionState


@with_config(STRICT)
class CreateQuestionRequest(TypedDict):
    """A new research question."""

    text: RequiredText
    scope: NotRequired[OptionalText]
    field: NotRequired[OptionalText]
    expected_output: NotRequired[OptionalText]
    assumptions: NotRequired[OptionalText]


@with_config(STRICT)
class UpdateQuestionRequest(TypedDict, total=False):
    """Only the fields to change on a research question, with its current version."""

    text: RequiredText
    state: QuestionState
    scope: OptionalText
    field: OptionalText
    expected_output: OptionalText
    assumptions: OptionalText
    answer: RequiredText | None
    answer_behind: Annotated[list[RequiredText], Field(max_length=100)]
    dropped_because: RequiredText | None
    version: int


class QuestionResponse(BaseModel):
    """A research question as a caller gets it."""

    id: str
    text: str
    state: QuestionState
    scope: str
    field: str
    expected_output: str
    assumptions: str
    answer: str | None
    answer_behind: list[str]
    dropped_because: str | None
    version: int

    @classmethod
    def of(cls, question: Question) -> "QuestionResponse":
        """Build the answer for a research question."""
        return cls(
            id=question.id,
            text=question.text,
            state=question.state,
            scope=question.scope,
            field=question.field,
            expected_output=question.expected_output,
            assumptions=question.assumptions,
            answer=question.answer,
            answer_behind=list(question.answer_behind),
            dropped_because=question.dropped_because,
            version=question.version,
        )

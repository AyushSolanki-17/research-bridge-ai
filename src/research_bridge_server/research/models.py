"""Research questions, hypotheses, decisions, and the rules about them."""

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum

from research_bridge_server.research.exceptions import QuestionStateInvalid


class QuestionState(StrEnum):
    """Where a research question stands."""

    OPEN = "open"
    ANSWERED = "answered"
    DROPPED = "dropped"


class HypothesisState(StrEnum):
    """What the person says about a hypothesis."""

    UNTESTED = "untested"
    SUPPORTED = "supported"
    NOT_SUPPORTED = "not_supported"
    UNCLEAR = "unclear"


@dataclass(frozen=True, slots=True)
class RefusedOption:
    """An option that was considered and refused when making a decision."""

    option: str
    why: str


@dataclass(frozen=True, slots=True)
class Question:
    """A research question recorded for a project."""

    id: str
    project_id: str
    text: str
    state: QuestionState
    scope: str
    field: str
    expected_output: str
    assumptions: str
    answer: str | None
    dropped_because: str | None
    version: int

    def check_state(self) -> None:
        """Ensure an answered research question has an answer and a dropped one has a reason."""
        if self.state is QuestionState.ANSWERED and not (self.answer and self.answer.strip()):
            raise QuestionStateInvalid(
                "A research question cannot be marked answered without an answer. "
                "Write the answer first."
            )
        if self.state is QuestionState.DROPPED and not (
            self.dropped_because and self.dropped_because.strip()
        ):
            raise QuestionStateInvalid(
                "A research question cannot be marked dropped without a reason. "
                "Write why you dropped it first."
            )


@dataclass(frozen=True, slots=True)
class Hypothesis:
    """A testable expectation tied to a research question."""

    id: str
    project_id: str
    question_id: str
    text: str
    state: HypothesisState
    version: int


@dataclass(frozen=True, slots=True)
class Decision:
    """An immutable record of what was decided and why."""

    id: str
    project_id: str
    question_id: str | None
    text: str
    reason: str
    refused: tuple[RefusedOption, ...]
    decided_by: str
    decided_on: datetime
    replaces: str | None
    replaced_by: str | None

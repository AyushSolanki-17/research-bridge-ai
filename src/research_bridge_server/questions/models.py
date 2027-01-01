"""Research questions and the rules about them."""

from dataclasses import dataclass
from enum import StrEnum

from research_bridge_server.questions.exceptions import QuestionStateInvalid


class QuestionState(StrEnum):
    """Where a research question stands."""

    OPEN = "open"
    ANSWERED = "answered"
    DROPPED = "dropped"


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
    answer_behind: tuple[str, ...] = ()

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

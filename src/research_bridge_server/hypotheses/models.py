"""Hypotheses and the rules about them."""

from dataclasses import dataclass
from enum import StrEnum


class HypothesisState(StrEnum):
    """What the person says about a hypothesis."""

    UNTESTED = "untested"
    SUPPORTED = "supported"
    NOT_SUPPORTED = "not_supported"
    UNCLEAR = "unclear"


@dataclass(frozen=True, slots=True)
class Hypothesis:
    """A testable expectation tied to a research question."""

    id: str
    project_id: str
    question_id: str
    text: str
    state: HypothesisState
    version: int

"""Answers that a run gave, and how many there are."""

from dataclasses import dataclass
from enum import StrEnum


class AnswerFilter(StrEnum):
    """Which answers to list."""

    REPEATED = "repeated"
    WRONG = "wrong"
    MISSING = "missing"


@dataclass(frozen=True, slots=True)
class NewAnswer:
    """One answer as a script sent it."""

    document_id: str
    predicted: str | None
    expected: str | None
    is_right: bool | None
    is_missing: bool


@dataclass(frozen=True, slots=True)
class AnswerCounts:
    """How many answers a run sent, for how many documents."""

    answers: int
    documents: int
    repeated: int
    missing: int


@dataclass(frozen=True, slots=True)
class ScoredRun:
    """The run whose score is counted, and when."""

    project_id: str
    run_id: str

"""Data models for research suggestions proposed by agents."""

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum


class SuggestionKind(StrEnum):
    """What kind of research record an agent suggested."""

    QUESTION = "question"
    DECISION = "decision"
    PAPER = "paper"
    CLAIM = "claim"


class SuggestionState(StrEnum):
    """Lifecycle state of a suggestion."""

    PENDING = "pending"
    ACCEPTED = "accepted"
    REFUSED = "refused"


@dataclass(frozen=True, slots=True)
class Suggestion:
    """One item suggested by an agent for a person to accept or refuse."""

    id: str
    organization_id: str
    project_id: str
    task_id: str
    kind: SuggestionKind
    text: str
    reason: str
    sources: tuple[str, ...]
    agent: str
    model: str
    state: SuggestionState
    refusal_reason: str | None
    created_record_id: str | None
    decided_by: str | None
    decided_at: datetime | None
    created_at: datetime

"""Decisions and the rules about them."""

from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True, slots=True)
class RefusedOption:
    """An option that was considered and refused when making a decision."""

    option: str
    why: str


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

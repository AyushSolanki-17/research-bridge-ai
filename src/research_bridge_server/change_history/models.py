"""One change by one person, and what differed before and after."""

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum

type Value = str | int | list[str] | None
"""A field as people read it: names and ticket numbers, not IDs."""


class ChangeKind(StrEnum):
    """What happened."""

    CREATED = "created"
    CHANGED = "changed"
    MOVED = "moved"
    REORDERED = "reordered"
    BLOCKED = "blocked"
    UNBLOCKED = "unblocked"


@dataclass(frozen=True, slots=True)
class FieldChange:
    """One field before and after."""

    field: str
    before: Value
    after: Value


@dataclass(frozen=True, slots=True)
class HistoryLine:
    """One change by one person."""

    at: datetime
    person_id: str
    kind: ChangeKind
    text: str
    changes: tuple[FieldChange, ...] = ()
    person_name: str = "You"


@dataclass(frozen=True, slots=True)
class RecentChange:
    """One change to a ticket, with enough to recognise the ticket."""

    id: str
    """The ticket's ID."""
    project_id: str
    number: int
    title: str
    text: str
    at: datetime


def compare(before: Mapping[str, Value], after: Mapping[str, Value]) -> tuple[FieldChange, ...]:
    """Return the fields that differ."""
    return tuple(
        FieldChange(field, before[field], value)
        for field, value in after.items()
        if before[field] != value
    )

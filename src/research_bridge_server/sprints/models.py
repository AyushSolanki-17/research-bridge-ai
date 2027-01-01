"""A sprint, and what a person sees about it."""

import datetime
from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum

from research_bridge_server.core.exceptions import InvalidInputError

MAX_TICKETS_PER_PART = 8


class SprintPlanState(StrEnum):
    """The person's lifecycle state for a sprint."""

    PLANNED = "planned"
    ACTIVE = "active"
    FINISHED = "finished"


class SprintStatus(StrEnum):
    """Worked out from the tickets, never chosen by a person."""

    READY = "ready"
    WAITING = "waiting"
    STARTED = "started"
    DONE = "done"


@dataclass(frozen=True, slots=True)
class SprintPart:
    """One fixed pull-request part of a sprint."""

    number: int
    ticket_ids: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class StateCounts:
    """How many shown tickets in the sprint are in each column."""

    todo: int = 0
    in_progress: int = 0
    review: int = 0
    done: int = 0


@dataclass(frozen=True, slots=True)
class Sprint:
    """A group of tickets with one goal."""

    id: str
    project_id: str
    title: str
    goal: str
    order: int
    """Its place among the project's sprints, from 1."""
    start_date: datetime.date | None = None
    end_date: datetime.date | None = None
    plan_state: SprintPlanState = SprintPlanState.PLANNED
    started_at: datetime.datetime | None = None
    finished_at: datetime.datetime | None = None
    parts: tuple[SprintPart, ...] = ()


@dataclass(frozen=True, slots=True)
class SprintOutlook:
    """Whether a sprint can start, its counts, and its place in the diagram."""

    sprint: Sprint
    status: SprintStatus
    waiting_for: tuple[str, ...]
    """Titles of the sprints, or of tickets without a sprint, that must be finished first."""
    needs: tuple[str, ...]
    """IDs of every sprint before this one, also finished ones. These are the arrows."""
    column: int
    """The time step, from 0. Sprints in one column do not need each other."""
    ticket_count: int
    done_count: int
    counts: StateCounts = StateCounts()


@dataclass(frozen=True, slots=True)
class TimelineEntry:
    """One dated item on a project's timeline."""

    kind: str
    id: str
    title: str
    date: datetime.date
    end_date: datetime.date | None = None
    status: str = ""
    replaces_id: str | None = None


def check_dates(start_date: datetime.date | None, end_date: datetime.date | None) -> None:
    """Raise InvalidInputError if a sprint ends before it starts."""
    if start_date is not None and end_date is not None and end_date < start_date:
        raise InvalidInputError("A sprint's end date cannot be before its start date.")


def split_into_parts(
    ticket_ids: Sequence[str], max_per_part: int = MAX_TICKETS_PER_PART
) -> tuple[SprintPart, ...]:
    """Split ticket IDs into nearly equal parts of at most `max_per_part` tickets each."""
    total = len(ticket_ids)
    if total == 0:
        return ()
    part_count = (total + max_per_part - 1) // max_per_part
    base, extra = divmod(total, part_count)
    parts: list[SprintPart] = []
    offset = 0
    for index in range(part_count):
        size = base + (1 if index < extra else 0)
        chunk = tuple(ticket_ids[offset : offset + size])
        parts.append(SprintPart(number=index + 1, ticket_ids=chunk))
        offset += size
    return tuple(parts)


def part_of_ticket(parts: tuple[SprintPart, ...], ticket_id: str) -> int | None:
    """Return the fixed part number that holds this ticket, or None."""
    for part in parts:
        if ticket_id in part.ticket_ids:
            return part.number
    return None


def assign_ticket_to_part(
    parts: tuple[SprintPart, ...], ticket_id: str, max_per_part: int = MAX_TICKETS_PER_PART
) -> tuple[SprintPart, ...]:
    """Place a late-added ticket into the smallest fixed part, or open a new one if full."""
    if part_of_ticket(parts, ticket_id) is not None:
        return parts
    if not parts:
        return (SprintPart(number=1, ticket_ids=(ticket_id,)),)
    smallest_idx = min(range(len(parts)), key=lambda idx: len(parts[idx].ticket_ids))
    if len(parts[smallest_idx].ticket_ids) >= max_per_part:
        return (*parts, SprintPart(number=len(parts) + 1, ticket_ids=(ticket_id,)))
    updated = list(parts)
    chosen = updated[smallest_idx]
    updated[smallest_idx] = SprintPart(
        number=chosen.number, ticket_ids=(*chosen.ticket_ids, ticket_id)
    )
    return tuple(updated)

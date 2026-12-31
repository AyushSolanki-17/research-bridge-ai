"""Epics, their derived states, and ticket groupings."""

from dataclasses import dataclass
from enum import StrEnum


class EpicState(StrEnum):
    """Where an epic stands."""

    NOT_STARTED = "not_started"
    IN_PROGRESS = "in_progress"
    DONE = "done"
    STOPPED = "stopped"


def compute_epic_state(ticket_states: list[str], *, stopped: bool) -> EpicState:
    """Compute an epic's state from its tickets unless a person stopped it."""
    if stopped:
        return EpicState.STOPPED
    if not ticket_states or all(state == "todo" for state in ticket_states):
        return EpicState.NOT_STARTED
    if all(state == "done" for state in ticket_states):
        return EpicState.DONE
    return EpicState.IN_PROGRESS


@dataclass(frozen=True, slots=True)
class EpicTicket:
    """Short view of a ticket inside an epic."""

    id: str
    key: str
    title: str
    state: str


@dataclass(frozen=True, slots=True)
class SprintGroup:
    """Tickets belonging to one sprint (or unassigned)."""

    sprint_id: str | None
    sprint_title: str
    tickets: tuple[EpicTicket, ...]


@dataclass(frozen=True, slots=True)
class OutcomeItem:
    """A claim, decision or artifact linked to a ticket in an epic."""

    id: str
    title: str
    state: str | None


@dataclass(frozen=True, slots=True)
class Epic:
    """One epic grouping tickets across sprints."""

    id: str
    project_id: str
    number: str
    title: str
    goal: str
    done_when: str
    stop_when: str
    state: EpicState
    stopped_reason: str | None
    tickets_by_sprint: tuple[SprintGroup, ...]
    outcomes: dict[str, tuple[OutcomeItem, ...]]
    version: int

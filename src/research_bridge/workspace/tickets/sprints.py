"""A sprint, and what a person sees about it."""

from dataclasses import dataclass
from enum import StrEnum


@dataclass(frozen=True, slots=True)
class Sprint:
    """A group of tickets with one goal."""

    id: str
    project_id: str
    title: str
    goal: str
    order: int
    """Its place among the project's sprints, from 1."""


class SprintStatus(StrEnum):
    """Worked out from the tickets, never chosen by a person."""

    READY = "ready"
    WAITING = "waiting"
    STARTED = "started"
    DONE = "done"


@dataclass(frozen=True, slots=True)
class SprintOutlook:
    """Whether a sprint can start, and its place in the diagram."""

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

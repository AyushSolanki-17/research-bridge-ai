"""A ticket and the rules about one ticket. `board.py` has the rules between tickets."""

from collections.abc import Sequence
from dataclasses import dataclass, replace
from datetime import datetime
from enum import StrEnum

from research_bridge_server.projects.models import Part
from research_bridge_server.tickets.exceptions import (
    BlockRefused,
    ChecksMissing,
    MoveRefused,
    TicketChangedMeanwhile,
)


class Side(StrEnum):
    """Which half of the product the work belongs to."""

    RESEARCH = "research"
    ENGINEERING = "engineering"
    SHARED = "shared"

    @property
    def part(self) -> Part | None:
        """The part that must be turned on, or None for shared work."""
        return None if self is Side.SHARED else Part(self.value)


class Priority(StrEnum):
    """How important a ticket is."""

    HIGH = "high"
    NORMAL = "normal"
    LOW = "low"


class TicketState(StrEnum):
    """The steps of a ticket, in order."""

    TODO = "todo"
    IN_PROGRESS = "in_progress"
    REVIEW = "review"
    DONE = "done"

    @property
    def label(self) -> str:
        """The name that people see."""
        return self.value.replace("todo", "to do").replace("_", " ").capitalize()

    @property
    def step(self) -> int:
        """Its place in the order, from 0."""
        return list(TicketState).index(self)


@dataclass(frozen=True, slots=True)
class Block:
    """Why a ticket cannot go on, and since when."""

    note: str
    since: datetime


@dataclass(frozen=True, slots=True)
class TicketNotice:
    """The few facts about a ticket that a person needs outside its board."""

    id: str
    project_id: str
    number: int
    title: str
    side: Side
    state: TicketState
    state_since: datetime
    block: Block | None


@dataclass(frozen=True, slots=True)
class Ticket:
    """One piece of work. A state machine: it moves one step at a time."""

    id: str
    project_id: str
    number: int
    title: str
    description: str
    side: Side
    checks: tuple[str, ...]
    priority: Priority
    reason: str
    state_since: datetime
    needs: tuple[str, ...] = ()
    """IDs of tickets in the same project that must be Done first."""
    parent_id: str | None = None
    sprint_id: str | None = None
    epic_id: str | None = None
    state: TicketState = TicketState.TODO
    block: Block | None = None
    position: int = 0
    """Its place in the column of its state. Lower is higher up."""
    version: int = 1
    """Grows with each change."""

    def __post_init__(self) -> None:
        """Refuse a ticket that breaks its own rules. Raises ChecksMissing."""
        if self.state is not TicketState.TODO and not self.checks:
            raise ChecksMissing(
                "Work that has started needs at least one check that shows it is finished."
            )

    def require_version(self, version: int) -> None:
        """Raise TicketChangedMeanwhile unless this is the version the person saw."""
        if version != self.version:
            raise TicketChangedMeanwhile(
                "This ticket was changed meanwhile, so your change was not saved. Load it again "
                "and repeat your change."
            )

    def move_to(self, state: TicketState, open_needs: Sequence[str], now: datetime) -> "Ticket":
        """Return the ticket one step forward or back.

        `open_needs` names the needed tickets that are not Done. Raises MoveRefused.
        """
        if abs(state.step - self.state.step) != 1:
            raise MoveRefused(
                f"A ticket moves one step at a time. This one is in {self.state.label}, so it "
                f"cannot go to {state.label}."
            )
        if self.state is TicketState.TODO:
            self._require_can_start(open_needs)
        if state is TicketState.DONE and self.block:
            raise MoveRefused("This ticket is blocked. Unblock it before you mark it Done.")
        return replace(self, state=state, state_since=now)

    def _require_can_start(self, open_needs: Sequence[str]) -> None:
        if self.block:
            raise MoveRefused("This ticket is blocked. Unblock it before you start it.")
        if open_needs:
            raise MoveRefused(f"This ticket needs {', '.join(open_needs)} to be Done first.")
        if not self.checks:
            raise MoveRefused("Add at least one check before you start this ticket.")

    def can_start(self, open_needs: Sequence[str]) -> bool:
        """Whether it is in To do and nothing stops it."""
        if self.state is not TicketState.TODO:
            return False
        return not self.block and not open_needs and bool(self.checks)

    def block_because(self, note: str, now: datetime) -> "Ticket":
        """Return the blocked ticket. A new note replaces an old one. Raises BlockRefused."""
        if self.state is TicketState.DONE:
            raise BlockRefused("This ticket is Done, so nothing can block it.")
        return replace(self, block=Block(note, self.block.since if self.block else now))

    def unblock(self) -> "Ticket":
        """Return the ticket without its block. Raises BlockRefused."""
        if not self.block:
            raise BlockRefused("This ticket is not blocked.")
        return replace(self, block=None)

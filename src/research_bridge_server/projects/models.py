"""A project and the rules about it."""

from dataclasses import dataclass
from datetime import date, datetime
from enum import StrEnum

from research_bridge_server.projects.exceptions import PartTurnedOff


class Part(StrEnum):
    """One half of the product, which a project can use or not."""

    RESEARCH = "research"
    ENGINEERING = "engineering"


class ProjectKind(StrEnum):
    """Which parts a project uses."""

    ENGINEERING = "engineering"
    RESEARCH = "research"
    BOTH = "both"


class ProjectState(StrEnum):
    """Lifecycle state of a project."""

    ACTIVE = "active"
    ARCHIVED = "archived"
    DELETED = "deleted"


_PARTS = {
    ProjectKind.ENGINEERING: (Part.ENGINEERING,),
    ProjectKind.RESEARCH: (Part.RESEARCH,),
    ProjectKind.BOTH: (Part.RESEARCH, Part.ENGINEERING),
}


@dataclass(frozen=True, slots=True)
class Milestone:
    """A step towards the goal. It may have no date yet."""

    id: str
    name: str
    due_on: date | None
    done_at: datetime | None

    def is_overdue(self, today: date) -> bool:
        """Whether its day has passed and it is not done."""
        return self.done_at is None and self.due_on is not None and self.due_on < today


@dataclass(frozen=True, slots=True)
class Project:
    """A piece of work with one goal."""

    id: str
    name: str
    short_name: str
    goal: str
    kind: ProjectKind
    milestones: tuple[Milestone, ...] = ()
    uses_epics: bool = True
    state: ProjectState = ProjectState.ACTIVE
    archived_at: datetime | None = None
    deleted_at: datetime | None = None

    @property
    def parts(self) -> tuple[Part, ...]:
        """The parts that are turned on."""
        return _PARTS[self.kind]

    def require_part(self, part: Part) -> None:
        """Raise PartTurnedOff if the project does not use the part.

        Every area calls this before it adds or changes a record that belongs to one part.
        """
        if part not in self.parts:
            raise PartTurnedOff(
                f"{part.capitalize()} is turned off in project {self.short_name}. "
                "Turn it on in the project's settings first. Its records are kept."
            )

    @property
    def deadlines(self) -> list[Milestone]:
        """Unfinished milestones that have a date, earliest first."""
        dated = [
            (milestone.due_on, milestone.name, milestone)
            for milestone in self.milestones
            if milestone.due_on and not milestone.done_at
        ]
        return [milestone for *_, milestone in sorted(dated, key=lambda entry: entry[:2])]

    @property
    def next_deadline(self) -> Milestone | None:
        """The earliest unfinished milestone, also when it is overdue."""
        return self.deadlines[0] if self.deadlines else None

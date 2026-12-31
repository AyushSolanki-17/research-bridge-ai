"""What can be refused about tickets and sprints."""

from research_bridge_server.errors import InputInvalid, NotFound, RefusedByRule


class TicketNotFound(NotFound):
    """There is no such ticket in the person's organization."""


class SprintNotFound(NotFound):
    """There is no such sprint in the person's organization."""


class LinkInvalid(InputInvalid):
    """A needed ticket, a parent or a sprint is not in the same project."""


class TicketChangedMeanwhile(RefusedByRule):
    """The person decided on an older version of the ticket."""


class MoveRefused(RefusedByRule):
    """The ticket may not take this step now."""


class BlockRefused(RefusedByRule):
    """The ticket cannot be blocked or unblocked now."""


class ChecksMissing(RefusedByRule):
    """Work that has started must say how it will be checked."""


class SubtaskRefused(RefusedByRule):
    """Subtasks have only one level."""


class CircleRefused(RefusedByRule):
    """Tickets or sprints would wait for each other, so none could start."""


class EpicsOff(RefusedByRule):
    """A ticket cannot change its epic while epics are turned off in the project."""

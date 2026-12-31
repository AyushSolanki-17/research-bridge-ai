"""What can be refused about tickets."""

from research_bridge_server.core.exceptions import ConflictError, InvalidInputError, NotFoundError


class TicketNotFound(NotFoundError):
    """There is no such ticket in the person's organization."""


class LinkInvalid(InvalidInputError):
    """A needed ticket, a parent or a sprint is not in the same project."""


class TicketChangedMeanwhile(ConflictError):
    """The person decided on an older version of the ticket."""


class MoveRefused(ConflictError):
    """The ticket may not take this step now."""


class BlockRefused(ConflictError):
    """The ticket cannot be blocked or unblocked now."""


class ChecksMissing(ConflictError):
    """Work that has started must say how it will be checked."""


class SubtaskRefused(ConflictError):
    """Subtasks have only one level."""


class CircleRefused(ConflictError):
    """Tickets or sprints would wait for each other, so none could start."""


class EpicsOff(ConflictError):
    """A ticket cannot change its epic while epics are turned off in the project."""

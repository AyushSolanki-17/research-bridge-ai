"""What can be refused about decisions."""

from research_bridge_server.core.exceptions import ConflictError, NotFoundError


class DecisionNotFound(NotFoundError):
    """There is no such decision in the person's organization."""


class DecisionAlreadyReplaced(ConflictError):
    """This decision has already been replaced by a newer decision."""

"""What can be refused about decisions."""

from research_bridge_server.core.exceptions import NotFound, RefusedByRule


class DecisionNotFound(NotFound):
    """There is no such decision in the person's organization."""


class DecisionAlreadyReplaced(RefusedByRule):
    """This decision has already been replaced by a newer decision."""

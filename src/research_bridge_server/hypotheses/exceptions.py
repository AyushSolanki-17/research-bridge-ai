"""What can be refused about hypotheses."""

from research_bridge_server.core.exceptions import ConflictError, NotFoundError


class HypothesisNotFound(NotFoundError):
    """There is no such hypothesis in the person's organization."""


class HypothesisChanged(ConflictError):
    """The person changed an older version of a hypothesis."""

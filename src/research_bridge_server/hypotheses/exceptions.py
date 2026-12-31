"""What can be refused about hypotheses."""

from research_bridge_server.core.exceptions import NotFound, RefusedByRule


class HypothesisNotFound(NotFound):
    """There is no such hypothesis in the person's organization."""


class HypothesisChanged(RefusedByRule):
    """The person changed an older version of a hypothesis."""

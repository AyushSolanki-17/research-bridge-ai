"""What can be refused about experiments."""

from research_bridge_server.core.exceptions import NotFound, RefusedByRule


class ExperimentNotFound(NotFound):
    """There is no such experiment in the person's organization."""


class ExperimentChanged(RefusedByRule):
    """The person changed an older version of an experiment."""


class ExperimentMoveRefused(RefusedByRule):
    """The experiment cannot take this step from its current state or plan."""

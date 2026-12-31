"""What can be refused about experiments."""

from research_bridge_server.core.exceptions import ConflictError, NotFoundError


class ExperimentNotFound(NotFoundError):
    """There is no such experiment in the person's organization."""


class ExperimentChanged(ConflictError):
    """The person changed an older version of an experiment."""


class ExperimentMoveRefused(ConflictError):
    """The experiment cannot take this step from its current state or plan."""

"""What can be refused about sprints."""

from research_bridge_server.core.exceptions import ConflictError, NotFoundError


class SprintNotFound(NotFoundError):
    """There is no such sprint in the person's organization."""


class SprintHasOpenAgentWork(ConflictError):
    """An agent is currently working on a ticket in this sprint."""


class SprintTransitionRefused(ConflictError):
    """The sprint cannot change to that state."""

"""What can go wrong with agent tasks and their questions."""

from research_bridge_server.core.exceptions import (
    ConflictError,
    NotFoundError,
    PermissionDeniedError,
)


class AgentTaskNotFound(NotFoundError):
    """The task does not exist in this organization or is outside the allowed projects."""


class AgentQuestionNotFound(NotFoundError):
    """The agent question does not exist in this organization."""


class TaskAlreadyTaken(ConflictError):
    """Another agent already holds this task."""


class TaskRefused(ConflictError):
    """The requested change to this task is not allowed in its current state."""


class AgentForbidden(PermissionDeniedError):
    """The caller is not allowed to access this project or perform this action."""

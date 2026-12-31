"""Errors for agent connections, tasks, and questions."""

from research_bridge_server.core.exceptions import Forbidden, NotFound, RefusedByRule, Unauthorized


class AgentTaskNotFound(NotFound):
    """The task does not exist in this organization or is outside the allowed projects."""


class AgentConnectionNotFound(NotFound):
    """The agent connection does not exist in this organization."""


class AgentQuestionNotFound(NotFound):
    """The agent question does not exist in this organization."""


class TaskAlreadyTaken(RefusedByRule):
    """Another agent already holds this task."""


class TaskRefused(RefusedByRule):
    """The requested change to this task is not allowed in its current state."""


class AgentForbidden(Forbidden):
    """The caller is not allowed to access this project or perform this action."""


class AgentUnauthorized(Unauthorized):
    """The agent token is missing, invalid, revoked, or expired."""

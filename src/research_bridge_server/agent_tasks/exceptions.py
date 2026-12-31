"""What can go wrong with agent tasks and their questions."""

from research_bridge_server.core.exceptions import Forbidden, NotFound, RefusedByRule


class AgentTaskNotFound(NotFound):
    """The task does not exist in this organization or is outside the allowed projects."""


class AgentQuestionNotFound(NotFound):
    """The agent question does not exist in this organization."""


class TaskAlreadyTaken(RefusedByRule):
    """Another agent already holds this task."""


class TaskRefused(RefusedByRule):
    """The requested change to this task is not allowed in its current state."""


class AgentForbidden(Forbidden):
    """The caller is not allowed to access this project or perform this action."""

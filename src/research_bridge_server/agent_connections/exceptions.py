"""What can go wrong with agent connections."""

from research_bridge_server.core.exceptions import AuthenticationError, NotFoundError


class AgentConnectionNotFound(NotFoundError):
    """The agent connection does not exist in this organization."""


class AgentUnauthorized(AuthenticationError):
    """The agent token is missing, invalid, revoked, or expired."""

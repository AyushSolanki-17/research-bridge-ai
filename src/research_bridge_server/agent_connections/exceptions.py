"""What can go wrong with agent connections."""

from research_bridge_server.core.exceptions import NotFound, Unauthorized


class AgentConnectionNotFound(NotFound):
    """The agent connection does not exist in this organization."""


class AgentUnauthorized(Unauthorized):
    """The agent token is missing, invalid, revoked, or expired."""

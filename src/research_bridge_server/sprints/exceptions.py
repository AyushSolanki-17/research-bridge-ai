"""What can be refused about sprints."""

from research_bridge_server.core.exceptions import NotFoundError


class SprintNotFound(NotFoundError):
    """There is no such sprint in the person's organization."""

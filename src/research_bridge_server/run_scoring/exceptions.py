"""What can go wrong with the answers of a run."""

from research_bridge_server.core.exceptions import InvalidInputError


class AnswerFilterUnknown(InvalidInputError):
    """There is no such filter for answers."""

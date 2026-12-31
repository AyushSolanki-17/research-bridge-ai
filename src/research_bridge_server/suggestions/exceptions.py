"""What can go wrong with suggestions."""

from research_bridge_server.core.exceptions import ConflictError, NotFoundError


class SuggestionNotFound(NotFoundError):
    """The suggestion does not exist in this organization."""


class SuggestionAlreadyDecided(ConflictError):
    """The suggestion was already accepted or refused."""

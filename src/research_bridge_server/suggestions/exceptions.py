"""What can go wrong with suggestions."""

from research_bridge_server.core.exceptions import NotFound, RefusedByRule


class SuggestionNotFound(NotFound):
    """The suggestion does not exist in this organization."""


class SuggestionAlreadyDecided(RefusedByRule):
    """The suggestion was already accepted or refused."""

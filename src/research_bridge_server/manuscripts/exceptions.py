"""What can be refused about manuscripts, sections and authors."""

from research_bridge_server.core.exceptions import NotFound, RefusedByRule


class ManuscriptNotFound(NotFound):
    """There is no such manuscript in the person's organization."""


class SectionNotFound(NotFound):
    """There is no such section in this manuscript."""


class AuthorNotFound(NotFound):
    """There is no such author in this manuscript."""


class ManuscriptChanged(RefusedByRule):
    """The person changed an older version of a manuscript."""

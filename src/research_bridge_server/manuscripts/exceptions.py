"""What can be refused about manuscripts, sections and authors."""

from research_bridge_server.core.exceptions import ConflictError, NotFoundError


class ManuscriptNotFound(NotFoundError):
    """There is no such manuscript in the person's organization."""


class SectionNotFound(NotFoundError):
    """There is no such section in this manuscript."""


class AuthorNotFound(NotFoundError):
    """There is no such author in this manuscript."""


class ManuscriptChanged(ConflictError):
    """The person changed an older version of a manuscript."""

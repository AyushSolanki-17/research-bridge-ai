"""What can be refused about links."""

from research_bridge_server.core.exceptions import ConflictError, NotFoundError


class LinkNotFound(NotFoundError):
    """There is no such link in the person's organization."""


class LinkedRecordNotFound(NotFoundError):
    """One of the records does not exist in the person's organization."""


class LinkPairRefused(ConflictError):
    """This pair of record kinds cannot be linked."""


class LinkAlreadyExists(ConflictError):
    """These two records are already linked."""


class CrossProjectLinkRefused(ConflictError):
    """Both ends of a link must belong to the same project."""


class RecordHasLinks(ConflictError):
    """A record with links cannot be deleted before its links are removed."""

"""What can be refused about links."""

from research_bridge_server.core.exceptions import NotFound, RefusedByRule


class LinkNotFound(NotFound):
    """There is no such link in the person's organization."""


class LinkedRecordNotFound(NotFound):
    """One of the records does not exist in the person's organization."""


class LinkPairRefused(RefusedByRule):
    """This pair of record kinds cannot be linked."""


class LinkAlreadyExists(RefusedByRule):
    """These two records are already linked."""


class CrossProjectLinkRefused(RefusedByRule):
    """Both ends of a link must belong to the same project."""


class RecordHasLinks(RefusedByRule):
    """A record with links cannot be deleted before its links are removed."""

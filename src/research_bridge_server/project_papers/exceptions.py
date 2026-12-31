"""What can be refused about project papers and notes."""

from research_bridge_server.core.exceptions import ConflictError, InvalidInputError, NotFoundError


class PaperNotFound(NotFoundError):
    """There is no such project paper in the person's organization."""


class NoteNotFound(NotFoundError):
    """There is no such note in the person's organization."""


class InvalidDoi(InvalidInputError):
    """The DOI does not look like a valid DOI."""


class PaperAlreadyAdded(ConflictError):
    """This DOI is already in the project."""


class PaperHasNotes(ConflictError):
    """The paper still has notes and cannot be deleted without confirming."""


class PaperChanged(ConflictError):
    """The person changed an older version of a paper."""


class NoteChanged(ConflictError):
    """The person changed an older version of a note."""

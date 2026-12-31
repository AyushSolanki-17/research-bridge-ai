"""What can be refused about project papers and notes."""

from research_bridge_server.core.exceptions import InputInvalid, NotFound, RefusedByRule


class PaperNotFound(NotFound):
    """There is no such project paper in the person's organization."""


class NoteNotFound(NotFound):
    """There is no such note in the person's organization."""


class InvalidDoi(InputInvalid):
    """The DOI does not look like a valid DOI."""


class PaperAlreadyAdded(RefusedByRule):
    """This DOI is already in the project."""


class PaperHasNotes(RefusedByRule):
    """The paper still has notes and cannot be deleted without confirming."""


class PaperChanged(RefusedByRule):
    """The person changed an older version of a paper."""


class NoteChanged(RefusedByRule):
    """The person changed an older version of a note."""

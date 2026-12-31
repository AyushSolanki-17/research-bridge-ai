"""What can be refused about epics."""

from research_bridge_server.core.exceptions import ConflictError, NotFoundError


class EpicNotFound(NotFoundError):
    """There is no such epic in the person's organization."""


class EpicChanged(ConflictError):
    """The person changed an older version of an epic."""


class EpicsTurnedOff(ConflictError):
    """Epics are turned off in this project. Existing epics are kept."""


class EpicStopReasonMissing(ConflictError):
    """Stopping an epic requires a reason."""

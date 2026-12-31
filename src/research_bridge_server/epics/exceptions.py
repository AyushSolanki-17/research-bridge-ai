"""What can be refused about epics."""

from research_bridge_server.core.exceptions import NotFound, RefusedByRule


class EpicNotFound(NotFound):
    """There is no such epic in the person's organization."""


class EpicChanged(RefusedByRule):
    """The person changed an older version of an epic."""


class EpicsTurnedOff(RefusedByRule):
    """Epics are turned off in this project. Existing epics are kept."""


class EpicStopReasonMissing(RefusedByRule):
    """Stopping an epic requires a reason."""

"""What can be refused about a project."""

from research_bridge_server.core.exceptions import NotFound, RefusedByRule


class ProjectNotFound(NotFound):
    """There is no such project in the person's organization."""


class MilestoneNotFound(NotFound):
    """There is no such milestone in this project."""


class ShortNameTaken(RefusedByRule):
    """Another project of the organization has this short name."""


class PartTurnedOff(RefusedByRule):
    """The project does not use this part now. Its records are kept."""


class ProjectArchived(RefusedByRule):
    """An archived project cannot be changed until it is unarchived."""


class ProjectDeleted(RefusedByRule):
    """A deleted project cannot be changed until it is restored."""


class ShortNameMismatch(RefusedByRule):
    """The typed short name does not match this project."""


class RecoveryExpired(RefusedByRule):
    """The 30-day recovery period for this project has passed."""

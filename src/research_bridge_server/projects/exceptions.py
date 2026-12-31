"""What can be refused about a project."""

from research_bridge_server.core.exceptions import ConflictError, NotFoundError


class ProjectNotFound(NotFoundError):
    """There is no such project in the person's organization."""


class MilestoneNotFound(NotFoundError):
    """There is no such milestone in this project."""


class ShortNameTaken(ConflictError):
    """Another project of the organization has this short name."""


class PartTurnedOff(ConflictError):
    """The project does not use this part now. Its records are kept."""


class ProjectArchived(ConflictError):
    """An archived project cannot be changed until it is unarchived."""


class ProjectDeleted(ConflictError):
    """A deleted project cannot be changed until it is restored."""


class ShortNameMismatch(ConflictError):
    """The typed short name does not match this project."""


class RecoveryExpired(ConflictError):
    """The 30-day recovery period for this project has passed."""

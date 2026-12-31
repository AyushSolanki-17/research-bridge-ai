"""What can be refused about a project."""

from research_bridge.workspace.errors import NotFound, RefusedByRule


class ProjectNotFound(NotFound):
    """There is no such project in the person's organization."""


class MilestoneNotFound(NotFound):
    """There is no such milestone in this project."""


class ShortNameTaken(RefusedByRule):
    """Another project of the organization has this short name."""


class PartTurnedOff(RefusedByRule):
    """The project does not use this part now. Its records are kept."""

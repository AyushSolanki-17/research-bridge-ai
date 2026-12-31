"""How sprints learn about their tickets without importing them."""

from collections.abc import Sequence
from typing import Protocol

from research_bridge_server.projects.models import Project
from research_bridge_server.sprints.models import Sprint, SprintOutlook


class SprintProgress(Protocol):
    """Port. The tickets area answers it, because a sprint's status comes from its tickets."""

    def outlooks(self, project: Project, sprints: Sequence[Sprint]) -> Sequence[SprintOutlook]:
        """Return every sprint in its order, with whether it can start."""
        ...

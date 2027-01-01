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

    def ticket_ids_in(self, project: Project, sprint_id: str) -> Sequence[str]:
        """Return the IDs of all shown tickets in this sprint, in board order."""
        ...

    def move_unfinished(
        self, project: Project, from_sprint_id: str, to_sprint_id: str | None
    ) -> Sequence[str]:
        """Move every unfinished ticket to another sprint (or None) and return moved IDs."""
        ...

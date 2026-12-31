"""Keeps the deadline of a manuscript as a milestone of its project."""

from datetime import date

from research_bridge_server.projects.milestone_service import MilestoneService
from research_bridge_server.projects.service import ProjectService


class ManuscriptDeadlines:
    """Adds, moves and finishes the milestones that belong to manuscripts."""

    def __init__(self, projects: ProjectService, milestones: MilestoneService) -> None:
        self._projects = projects
        self._milestones = milestones

    def add(self, project_id: str, title: str, deadline: date) -> str:
        """Add a milestone for this manuscript and return its ID."""
        before = {milestone.id for milestone in self._projects.find(project_id).milestones}
        project = self._milestones.add(
            project_id, {"name": f"{title} deadline", "due_on": deadline}
        )
        return next(milestone.id for milestone in project.milestones if milestone.id not in before)

    def move(
        self, project_id: str, milestone_id: str | None, title: str, deadline: date | None
    ) -> str | None:
        """Set or remove the deadline. Returns the ID of its milestone, if there is one."""
        if deadline is None:
            if milestone_id is not None:
                self._milestones.delete(project_id, milestone_id)
            return None
        if milestone_id is None:
            return self.add(project_id, title, deadline)
        self._milestones.change(project_id, milestone_id, {"due_on": deadline})
        return milestone_id

    def finish(self, project_id: str, milestone_id: str, *, done: bool) -> None:
        """Mark the deadline as met, or open it again."""
        self._milestones.change(project_id, milestone_id, {"done": done})

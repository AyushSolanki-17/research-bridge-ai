"""Timeline entries contributed by manuscripts (paper deadlines)."""

from collections.abc import Sequence

from sqlalchemy import Connection

from research_bridge_server.manuscripts.repository import ManuscriptRepository
from research_bridge_server.projects.models import Project
from research_bridge_server.sprints.models import TimelineEntry


def paper_deadlines(
    connection: Connection, organization_id: str, project: Project
) -> Sequence[TimelineEntry]:
    """Return dated paper deadlines from manuscripts tied to dated milestones."""
    milestones = {m.id: m for m in project.milestones if m.due_on is not None}
    if not milestones:
        return ()
    rows = ManuscriptRepository(connection, organization_id).list_rows(project.id)
    entries: list[TimelineEntry] = []
    for row in rows:
        milestone = milestones.get(row.milestone_id)
        if milestone is not None and milestone.due_on is not None:
            entries.append(
                TimelineEntry(
                    kind="paper_deadline",
                    id=row.id,
                    title=row.title,
                    date=milestone.due_on,
                    status=row.state,
                    replaces_id=milestone.id,
                )
            )
    return entries

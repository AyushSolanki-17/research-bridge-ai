"""What a person can do with epics."""

import logging
from collections import defaultdict
from collections.abc import Sequence
from datetime import datetime
from typing import Any
from uuid import uuid4

from sqlalchemy import Connection, Row

from research_bridge_server.core.identity import Person
from research_bridge_server.epics.exceptions import (
    EpicChanged,
    EpicNotFound,
    EpicStopReasonMissing,
    EpicsTurnedOff,
)
from research_bridge_server.epics.models import (
    Epic,
    EpicTicket,
    OutcomeItem,
    SprintGroup,
    compute_epic_state,
)
from research_bridge_server.epics.repository import EpicRepository
from research_bridge_server.epics.schemas import EpicChanges, NewEpic
from research_bridge_server.projects.models import Project
from research_bridge_server.projects.service import ProjectService

logger = logging.getLogger(__name__)


class EpicService:
    """Epics of the person's organization, inside one transaction."""

    def __init__(
        self,
        connection: Connection,
        person: Person,
        now: datetime,
        projects: ProjectService,
    ) -> None:
        self._store = EpicRepository(connection, person.organization_id)
        self._person = person
        self._now = now
        self._projects = projects

    def list_all(self, project_id: str) -> Sequence[Epic]:
        """Return every epic in a project. Empty when epics are turned off."""
        project = self._projects.find(project_id)
        if not project.uses_epics:
            return []
        rows = self._store.list_rows(project_id)
        if not rows:
            return []
        tickets_map = self._store.tickets_for([row.id for row in rows])
        sprints = self._store.sprint_info(project_id)
        return [self._build(project, row, tickets_map.get(row.id, []), sprints) for row in rows]

    def find(self, epic_id: str) -> Epic:
        """Return one epic. Raises EpicNotFound or EpicsTurnedOff."""
        row = self._store.find_row(epic_id)
        if row is None:
            raise EpicNotFound("There is no such epic. It may be in another organization.")
        project = self._projects.find(row.project_id)
        if not project.uses_epics:
            raise EpicsTurnedOff(
                f"Epics are turned off in project {project.short_name}. "
                "Turn uses_epics on first. Existing epics are kept."
            )
        tickets = self._store.tickets_for([row.id]).get(row.id, [])
        sprints = self._store.sprint_info(row.project_id)
        return self._build(project, row, tickets, sprints)

    def create(self, project_id: str, new: NewEpic) -> Epic:
        """Create a new epic if epics are enabled on the project."""
        self._require_epics(project_id)
        epic_id = str(uuid4())
        self._store.add(
            {
                "id": epic_id,
                "project_id": project_id,
                "number": self._store.next_number(project_id),
                "title": new["title"],
                "goal": new.get("goal", ""),
                "done_when": new.get("done_when", ""),
                "stop_when": new.get("stop_when", ""),
                "stopped": False,
                "stopped_reason": None,
                "version": 1,
                "created_at": self._now,
                "created_by": self._person.id,
            }
        )
        logger.info("epic created", extra={"epic_id": epic_id})
        return self.find(epic_id)

    def change(self, epic_id: str, changes: EpicChanges) -> Epic:
        """Update an epic if its version matches."""
        if "version" not in changes:
            raise EpicChanged("Include the current version to change this epic. Reload the page.")
        row = self._store.find_row(epic_id, lock=True)
        if row is None:
            raise EpicNotFound("There is no such epic. It may be in another organization.")
        self._require_epics(row.project_id)
        if row.version != changes["version"]:
            raise EpicChanged(
                "This epic changed since you opened it. Reload the page and try again."
            )
        stopped = changes.get("stopped", bool(row.stopped))
        stopped_reason = changes.get("stopped_reason", row.stopped_reason)
        if stopped and not (stopped_reason and stopped_reason.strip()):
            raise EpicStopReasonMissing(
                "Stopping an epic requires a reason. Write why it stopped first."
            )
        saved = self._store.save(
            epic_id,
            {
                "title": changes.get("title", row.title),
                "goal": changes.get("goal", row.goal),
                "done_when": changes.get("done_when", row.done_when),
                "stop_when": changes.get("stop_when", row.stop_when),
                "stopped": stopped,
                "stopped_reason": stopped_reason if stopped else None,
            },
            expected_version=row.version,
        )
        if not saved:
            raise EpicChanged(
                "This epic changed since you opened it. Reload the page and try again."
            )
        logger.info("epic changed", extra={"epic_id": epic_id})
        return self.find(epic_id)

    def _require_epics(self, project_id: str) -> None:
        project = self._projects.lock(project_id)
        if not project.uses_epics:
            raise EpicsTurnedOff(
                f"Epics are turned off in project {project.short_name}. "
                "Turn uses_epics on first. Existing epics are kept."
            )

    def _build(
        self,
        project: Project,
        row: Row[tuple[Any, ...]],
        ticket_rows: Sequence[Row[tuple[Any, ...]]],
        sprints: dict[str, tuple[int, str]],
    ) -> Epic:
        grouped: dict[str | None, list[EpicTicket]] = defaultdict(list)
        ticket_ids: list[str] = []
        ticket_states: list[str] = []
        for t in ticket_rows:
            ticket_ids.append(t.id)
            ticket_states.append(t.state)
            grouped[t.sprint_id].append(
                EpicTicket(
                    id=t.id,
                    key=f"{project.short_name}-{t.number}",
                    title=t.title,
                    state=t.state,
                )
            )
        sprint_groups = [
            SprintGroup(
                sprint_id=sprint_id,
                sprint_title=sprints[sprint_id][1] if sprint_id in sprints else "No sprint",
                tickets=tuple(items),
            )
            for sprint_id, items in sorted(
                grouped.items(),
                key=lambda entry: (
                    entry[0] is None,
                    sprints[entry[0]][0] if entry[0] in sprints else 999999,
                ),
            )
        ]
        raw_outcomes = self._store.outcomes_for_tickets(ticket_ids)
        outcomes = {
            kind: tuple(OutcomeItem(id=item[0], title=item[1], state=item[2]) for item in items)
            for kind, items in raw_outcomes.items()
        }
        return Epic(
            id=row.id,
            project_id=row.project_id,
            number=f"{project.short_name}-E{row.number}",
            title=row.title,
            goal=row.goal,
            done_when=row.done_when,
            stop_when=row.stop_when,
            state=compute_epic_state(ticket_states, stopped=bool(row.stopped)),
            tickets_by_sprint=tuple(sprint_groups),
            outcomes=outcomes,
            stopped_reason=row.stopped_reason,
            version=row.version,
        )

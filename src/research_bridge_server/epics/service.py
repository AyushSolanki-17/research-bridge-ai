"""What a person can do with epics."""

import logging
from collections import defaultdict
from collections.abc import Mapping, Sequence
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
from research_bridge_server.epics.schemas import CreateEpicRequest, UpdateEpicRequest
from research_bridge_server.projects.models import Project
from research_bridge_server.projects.service import ProjectService
from research_bridge_server.traceability.models import RecordKind, RecordSummary
from research_bridge_server.traceability.service import LinkService

logger = logging.getLogger(__name__)

OUTCOME_KINDS = (RecordKind.CLAIM, RecordKind.DECISION, RecordKind.ARTIFACT)

SprintInfo = dict[str, tuple[int, str]]
"""The position and title of each sprint, by ID."""


class EpicService:
    """Epics of the person's organization, inside one transaction."""

    def __init__(
        self,
        connection: Connection,
        person: Person,
        now: datetime,
        projects: ProjectService,
        links: LinkService,
    ) -> None:
        self._store = EpicRepository(connection, person.organization_id)
        self._person = person
        self._now = now
        self._projects = projects
        self._links = links

    def list_all(self, project_id: str) -> Sequence[Epic]:
        """Return every epic in a project. Empty when epics are turned off."""
        project = self._projects.find(project_id)
        if not project.uses_epics:
            return []
        return self._build(project, self._store.list_rows(project_id))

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
        return self._build(project, [row])[0]

    def create(self, project_id: str, new: CreateEpicRequest) -> Epic:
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

    def change(self, epic_id: str, changes: UpdateEpicRequest) -> Epic:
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

    def _build(self, project: Project, rows: Sequence[Row[tuple[Any, ...]]]) -> list[Epic]:
        if not rows:
            return []
        tickets = self._store.tickets_for([row.id for row in rows])
        sprints = self._store.sprint_info(project.id)
        linked = self._links.linked_to_tickets(
            [ticket.id for group in tickets.values() for ticket in group], OUTCOME_KINDS
        )
        return [
            Epic(
                id=row.id,
                project_id=row.project_id,
                number=f"{project.short_name}-E{row.number}",
                title=row.title,
                goal=row.goal,
                done_when=row.done_when,
                stop_when=row.stop_when,
                state=compute_epic_state(
                    [ticket.state for ticket in tickets.get(row.id, ())], stopped=bool(row.stopped)
                ),
                tickets_by_sprint=_group_by_sprint(project, tickets.get(row.id, ()), sprints),
                outcomes=_collect_outcomes(tickets.get(row.id, ()), linked),
                stopped_reason=row.stopped_reason,
                version=row.version,
            )
            for row in rows
        ]


def _group_by_sprint(
    project: Project, tickets: Sequence[Row[tuple[Any, ...]]], sprints: SprintInfo
) -> tuple[SprintGroup, ...]:
    """Group tickets in the order of the sprints. Tickets without a sprint come last."""
    grouped: dict[str | None, list[EpicTicket]] = defaultdict(list)
    for ticket in tickets:
        key = f"{project.short_name}-{ticket.number}"
        grouped[ticket.sprint_id].append(
            EpicTicket(id=ticket.id, key=key, title=ticket.title, state=ticket.state)
        )
    in_order = sorted(
        (sprint_id for sprint_id in grouped if sprint_id is not None),
        key=lambda sprint_id: sprints[sprint_id][0],
    )
    groups = [
        SprintGroup(sprint_id, sprints[sprint_id][1], tuple(grouped[sprint_id]))
        for sprint_id in in_order
    ]
    if None in grouped:
        groups.append(SprintGroup(None, "No sprint", tuple(grouped[None])))
    return tuple(groups)


def _collect_outcomes(
    tickets: Sequence[Row[tuple[Any, ...]]],
    linked: Mapping[str, Sequence[tuple[RecordKind, RecordSummary]]],
) -> dict[str, tuple[OutcomeItem, ...]]:
    """Return the records that the tickets led to, by kind, each once."""
    found: dict[RecordKind, dict[str, OutcomeItem]] = defaultdict(dict)
    for ticket in tickets:
        for kind, record in linked.get(ticket.id, ()):
            found[kind][record.id] = OutcomeItem(record.id, record.title, record.state)
    return {
        kind.value: tuple(found[kind][record_id] for record_id in sorted(found[kind]))
        for kind in OUTCOME_KINDS
        if kind in found
    }

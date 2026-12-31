"""Records what a person did. Other areas call this inside their own transaction."""

import logging
from collections.abc import Sequence
from datetime import datetime

from sqlalchemy import Connection

from research_bridge_server.change_history.models import (
    ChangeKind,
    FieldChange,
    HistoryLine,
    RecentChange,
)
from research_bridge_server.change_history.repository import HistoryRepository
from research_bridge_server.core.identity import Person

logger = logging.getLogger(__name__)


class ChangeHistory:
    """The history of one organization, written in the name of one person."""

    def __init__(self, connection: Connection, person: Person, now: datetime) -> None:
        self._lines = HistoryRepository(connection, person.organization_id)
        self._person = person
        self._now = now

    def record_ticket(
        self,
        project_id: str,
        ticket_id: str,
        kind: ChangeKind,
        text: str,
        changes: tuple[FieldChange, ...] = (),
    ) -> None:
        """Remember what this person did to a ticket."""
        self._lines.add(project_id, self._line(kind, text, changes), ticket_id=ticket_id)
        logger.info("ticket %s", kind, extra={"ticket_id": ticket_id, "project_id": project_id})

    def record_sprint(
        self,
        project_id: str,
        sprint_id: str,
        kind: ChangeKind,
        text: str,
        changes: tuple[FieldChange, ...] = (),
    ) -> None:
        """Remember what this person did to a sprint."""
        self._lines.add(project_id, self._line(kind, text, changes), sprint_id=sprint_id)
        logger.info("sprint %s", kind, extra={"sprint_id": sprint_id, "project_id": project_id})

    def of_ticket(self, ticket_id: str) -> Sequence[HistoryLine]:
        """Return the newest lines of one ticket, newest first."""
        return self._lines.of_ticket(ticket_id)

    def list_recent(
        self, project_ids: Sequence[str], hidden: Sequence[tuple[str, str]], limit: int
    ) -> Sequence[RecentChange]:
        """Return the newest ticket changes of these projects, without the hidden sides."""
        return self._lines.list_recent(project_ids, hidden, limit)

    def _line(self, kind: ChangeKind, text: str, changes: tuple[FieldChange, ...]) -> HistoryLine:
        return HistoryLine(self._now, self._person.id, kind, text, changes)

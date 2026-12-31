"""Reads and writes epics and gathers their tickets and outcomes."""

from collections import defaultdict
from collections.abc import Sequence
from typing import Any

from sqlalchemy import (
    Boolean,
    Column,
    Connection,
    DateTime,
    Integer,
    MetaData,
    Row,
    Select,
    Table,
    Text,
    func,
    insert,
    or_,
    select,
    update,
)

from research_bridge_server.links.models import RecordKind
from research_bridge_server.links.registry import resolve_records

_metadata = MetaData()

_epics = Table(
    "epics",
    _metadata,
    Column("id", Text),
    Column("organization_id", Text),
    Column("project_id", Text),
    Column("number", Integer),
    Column("title", Text),
    Column("goal", Text),
    Column("done_when", Text),
    Column("stop_when", Text),
    Column("stopped", Boolean),
    Column("stopped_reason", Text),
    Column("version", Integer),
    Column("created_at", DateTime(timezone=True)),
    Column("created_by", Text),
)

_tickets = Table(
    "tickets",
    _metadata,
    Column("id", Text),
    Column("organization_id", Text),
    Column("project_id", Text),
    Column("epic_id", Text),
    Column("sprint_id", Text),
    Column("number", Integer),
    Column("title", Text),
    Column("state", Text),
)

_sprints = Table(
    "sprints",
    _metadata,
    Column("id", Text),
    Column("organization_id", Text),
    Column("project_id", Text),
    Column("title", Text),
    Column("position", Integer),
)

_links = Table(
    "links",
    _metadata,
    Column("organization_id", Text),
    Column("project_id", Text),
    Column("from_kind", Text),
    Column("from_id", Text),
    Column("to_kind", Text),
    Column("to_id", Text),
)

OUTCOME_KINDS = (RecordKind.CLAIM, RecordKind.DECISION, RecordKind.ARTIFACT)


class EpicStore:
    """Repository of epics. It sees only one organization."""

    def __init__(self, connection: Connection, organization_id: str) -> None:
        self._connection = connection
        self._organization_id = organization_id

    def list_rows(self, project_id: str) -> Sequence[Row[tuple[Any, ...]]]:
        """Return every epic row in a project, newest first."""
        return self._connection.execute(
            select(_epics)
            .where(_epics.c.organization_id == self._organization_id)
            .where(_epics.c.project_id == project_id)
            .order_by(_epics.c.number.desc(), _epics.c.id.desc())
        ).all()

    def find_row(self, epic_id: str, *, lock: bool = False) -> Row[tuple[Any, ...]] | None:
        """Return one epic row, or None if missing."""
        query: Select[tuple[Any, ...]] = (
            select(_epics)
            .where(_epics.c.organization_id == self._organization_id)
            .where(_epics.c.id == epic_id)
        )
        return self._connection.execute(query.with_for_update() if lock else query).first()

    def next_number(self, project_id: str) -> int:
        """Return the next epic number inside a project."""
        highest = self._connection.scalar(
            select(func.max(_epics.c.number))
            .where(_epics.c.organization_id == self._organization_id)
            .where(_epics.c.project_id == project_id)
        )
        return int(highest or 0) + 1

    def add(self, values: dict[str, object]) -> None:
        """Insert a new epic row."""
        self._connection.execute(
            insert(_epics).values(organization_id=self._organization_id, **values)
        )

    def save(self, epic_id: str, values: dict[str, object], expected_version: int) -> bool:
        """Update an epic row if its version matches."""
        result = self._connection.execute(
            update(_epics)
            .where(_epics.c.organization_id == self._organization_id)
            .where(_epics.c.id == epic_id)
            .where(_epics.c.version == expected_version)
            .values(version=expected_version + 1, **values)
        )
        return result.rowcount == 1

    def tickets_for(self, epic_ids: Sequence[str]) -> dict[str, list[Row[tuple[Any, ...]]]]:
        """Return ticket rows grouped by epic_id."""
        if not epic_ids:
            return {}
        rows = self._connection.execute(
            select(_tickets)
            .where(_tickets.c.organization_id == self._organization_id)
            .where(_tickets.c.epic_id.in_(epic_ids))
            .order_by(_tickets.c.number.asc())
        )
        grouped: dict[str, list[Row[tuple[Any, ...]]]] = defaultdict(list)
        for row in rows:
            grouped[row.epic_id].append(row)
        return grouped

    def sprint_info(self, project_id: str) -> dict[str, tuple[int, str]]:
        """Return {sprint_id: (position, title)} for a project."""
        rows = self._connection.execute(
            select(_sprints.c.id, _sprints.c.position, _sprints.c.title)
            .where(_sprints.c.organization_id == self._organization_id)
            .where(_sprints.c.project_id == project_id)
        )
        return {row.id: (row.position, row.title) for row in rows}

    def outcomes_for_tickets(
        self, ticket_ids: Sequence[str]
    ) -> dict[str, list[tuple[str, str, str | None]]]:
        """Return {kind: [(id, title, state), ...]} for linked claims, decisions and artifacts."""
        if not ticket_ids:
            return {}
        rows = self._connection.execute(
            select(_links.c.from_kind, _links.c.from_id, _links.c.to_kind, _links.c.to_id)
            .where(_links.c.organization_id == self._organization_id)
            .where(
                or_(
                    (_links.c.from_kind == RecordKind.TICKET) & (_links.c.from_id.in_(ticket_ids)),
                    (_links.c.to_kind == RecordKind.TICKET) & (_links.c.to_id.in_(ticket_ids)),
                )
            )
        )
        ids_by_kind: dict[RecordKind, set[str]] = defaultdict(set)
        for row in rows:
            if row.from_kind == RecordKind.TICKET and row.to_kind in OUTCOME_KINDS:
                ids_by_kind[RecordKind(row.to_kind)].add(row.to_id)
            elif row.to_kind == RecordKind.TICKET and row.from_kind in OUTCOME_KINDS:
                ids_by_kind[RecordKind(row.from_kind)].add(row.from_id)
        outcomes: dict[str, list[tuple[str, str, str | None]]] = {}
        for kind in OUTCOME_KINDS:
            ids = sorted(ids_by_kind.get(kind, set()))
            if not ids:
                continue
            resolved = resolve_records(self._connection, self._organization_id, kind, ids)
            items = [
                (record_id, resolved[record_id].title, resolved[record_id].state)
                for record_id in ids
                if record_id in resolved
            ]
            if items:
                outcomes[kind.value] = items
        return outcomes

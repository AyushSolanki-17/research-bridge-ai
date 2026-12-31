"""Reads and writes the shared links table."""

from collections.abc import Sequence
from typing import Any

from sqlalchemy import (
    Column,
    Connection,
    DateTime,
    Integer,
    MetaData,
    Row,
    Table,
    Text,
    and_,
    delete,
    or_,
    select,
)
from sqlalchemy.dialects.postgresql import insert as insert_or_skip

from research_bridge_server.links.models import Link, RecordKind

_metadata = MetaData()

# The migrations own the full definition. This names only what the queries use.
_links = Table(
    "links",
    _metadata,
    Column("id", Text),
    Column("organization_id", Text),
    Column("project_id", Text),
    Column("from_kind", Text),
    Column("from_id", Text),
    Column("to_kind", Text),
    Column("to_id", Text),
    Column("meaning", Text),
    Column("created_by", Text),
    Column("created_at", DateTime(timezone=True)),
)

_tickets = Table(
    "tickets",
    _metadata,
    Column("id", Text),
    Column("organization_id", Text),
    Column("project_id", Text),
    Column("number", Integer),
    Column("title", Text),
    Column("state", Text),
    Column("reason", Text),
)


class LinkStore:
    """Repository of links. It sees only the records of one organization."""

    def __init__(self, connection: Connection, organization_id: str) -> None:
        self._connection = connection
        self._organization_id = organization_id

    def find(self, link_id: str) -> Link | None:
        """Return one link, or None if missing in this organization."""
        row = self._connection.execute(
            select(_links)
            .where(_links.c.organization_id == self._organization_id)
            .where(_links.c.id == link_id)
        ).first()
        return _to_link(row) if row else None

    def for_record(self, kind: RecordKind, record_id: str) -> Sequence[Link]:
        """Return every link touching (kind, record_id) from either side."""
        rows = self._connection.execute(
            select(_links)
            .where(_links.c.organization_id == self._organization_id)
            .where(
                or_(
                    and_(_links.c.from_kind == kind, _links.c.from_id == record_id),
                    and_(_links.c.to_kind == kind, _links.c.to_id == record_id),
                )
            )
            .order_by(_links.c.created_at.desc(), _links.c.id.desc())
        )
        return [_to_link(row) for row in rows]

    def for_project(self, project_id: str) -> Sequence[Link]:
        """Return every link inside one project."""
        rows = self._connection.execute(
            select(_links)
            .where(_links.c.organization_id == self._organization_id)
            .where(_links.c.project_id == project_id)
        )
        return [_to_link(row) for row in rows]

    def add(self, link: Link) -> bool:
        """Save a new link. Returns False if the same link already exists."""
        statement = (
            insert_or_skip(_links)
            .values(
                id=link.id,
                organization_id=self._organization_id,
                project_id=link.project_id,
                from_kind=link.from_kind,
                from_id=link.from_id,
                to_kind=link.to_kind,
                to_id=link.to_id,
                meaning=link.meaning,
                created_by=link.created_by,
                created_at=link.created_at,
            )
            .on_conflict_do_nothing(constraint="links_unique_pair")
        )
        return self._connection.scalar(statement.returning(_links.c.id)) is not None

    def delete(self, link_id: str) -> None:
        """Remove one link."""
        self._connection.execute(
            delete(_links)
            .where(_links.c.organization_id == self._organization_id)
            .where(_links.c.id == link_id)
        )

    def has_links_for(self, kind: RecordKind, record_id: str) -> bool:
        """Return True if any link references (kind, record_id)."""
        found = self._connection.scalar(
            select(_links.c.id)
            .where(_links.c.organization_id == self._organization_id)
            .where(
                or_(
                    and_(_links.c.from_kind == kind, _links.c.from_id == record_id),
                    and_(_links.c.to_kind == kind, _links.c.to_id == record_id),
                )
            )
            .limit(1)
        )
        return found is not None

    def ticket_ids_with_reason_links(self, project_id: str) -> set[str]:
        """Return ticket IDs linked to a question, hypothesis or decision."""
        reason_kinds = (RecordKind.QUESTION, RecordKind.HYPOTHESIS, RecordKind.DECISION)
        rows = self._connection.execute(
            select(_links.c.from_kind, _links.c.from_id, _links.c.to_kind, _links.c.to_id)
            .where(_links.c.organization_id == self._organization_id)
            .where(_links.c.project_id == project_id)
        )
        found: set[str] = set()
        for row in rows:
            if row.from_kind == RecordKind.TICKET and row.to_kind in reason_kinds:
                found.add(row.from_id)
            elif row.to_kind == RecordKind.TICKET and row.from_kind in reason_kinds:
                found.add(row.to_id)
        return found

    def tickets_without_reason_rows(
        self, project_id: str, linked_ids: set[str]
    ) -> Sequence[dict[str, str]]:
        """Return tickets with empty own reason and no link to a research reason."""
        rows = self._connection.execute(
            select(
                _tickets.c.id,
                _tickets.c.number,
                _tickets.c.title,
                _tickets.c.state,
                _tickets.c.reason,
            )
            .where(_tickets.c.organization_id == self._organization_id)
            .where(_tickets.c.project_id == project_id)
            .order_by(_tickets.c.number.desc())
        )
        result: list[dict[str, str]] = []
        for row in rows:
            has_text = bool(row.reason and row.reason.strip())
            if not has_text and row.id not in linked_ids:
                result.append(
                    {
                        "id": row.id,
                        "number": str(row.number),
                        "title": row.title,
                        "state": row.state,
                    }
                )
        return result


def has_links(
    connection: Connection,
    organization_id: str,
    kind: RecordKind,
    record_id: str,
) -> bool:
    """Return True if any link references this record in the organization."""
    return LinkStore(connection, organization_id).has_links_for(kind, record_id)


def _to_link(row: Row[tuple[Any, ...]]) -> Link:
    return Link(
        id=row.id,
        project_id=row.project_id,
        from_kind=RecordKind(row.from_kind),
        from_id=row.from_id,
        to_kind=RecordKind(row.to_kind),
        to_id=row.to_id,
        meaning=row.meaning,
        created_by=row.created_by,
        created_at=row.created_at,
    )

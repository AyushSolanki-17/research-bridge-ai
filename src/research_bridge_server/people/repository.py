"""Reads and writes the people of an organization. It never reads a password hash."""

from collections.abc import Collection, Sequence
from datetime import datetime

from sqlalchemy import Connection, Row, func, select, update

from research_bridge_server.database.tables.people import people_table
from research_bridge_server.people.models import Member, Role

_SHOWN = [column for column in people_table.c if column.name != "password_hash"]


class PeopleRepository:
    """Repository of members."""

    def __init__(self, connection: Connection) -> None:
        self._connection = connection

    def find(self, organization_id: str, person_id: str) -> Member | None:
        """Find an active person within one organization."""
        row = self._connection.execute(
            select(*_SHOWN)
            .where(people_table.c.organization_id == organization_id)
            .where(people_table.c.id == person_id)
            .where(people_table.c.removed_at.is_(None))
        ).first()
        return None if row is None else _to_member(row)

    def list_people(self, organization_id: str) -> Sequence[Member]:
        """List active people in an organization, by join time."""
        rows = self._connection.execute(
            select(*_SHOWN)
            .where(people_table.c.organization_id == organization_id)
            .where(people_table.c.removed_at.is_(None))
            .order_by(people_table.c.joined_at.asc(), people_table.c.name.asc())
        )
        return [_to_member(row) for row in rows]

    def names_by_ids(self, organization_id: str, person_ids: Collection[str]) -> dict[str, str]:
        """Map person IDs to display names, including removed people so history keeps names."""
        if not person_ids:
            return {}
        rows = self._connection.execute(
            select(people_table.c.id, people_table.c.name)
            .where(people_table.c.organization_id == organization_id)
            .where(people_table.c.id.in_(person_ids))
        )
        return {row.id: row.name for row in rows}

    def count_active_owners(self, organization_id: str) -> int:
        """Count active owners in an organization."""
        count = self._connection.execute(
            select(func.count())
            .select_from(people_table)
            .where(people_table.c.organization_id == organization_id)
            .where(people_table.c.role == Role.OWNER)
            .where(people_table.c.removed_at.is_(None))
        ).scalar_one()
        return int(count)

    def save_role(self, organization_id: str, person_id: str, role: Role) -> None:
        """Change a person's role within an organization."""
        self._connection.execute(
            update(people_table)
            .where(people_table.c.organization_id == organization_id)
            .where(people_table.c.id == person_id)
            .values(role=role)
        )

    def mark_removed(self, organization_id: str, person_id: str, now: datetime) -> None:
        """Soft-remove a person so their work and history remain intact."""
        self._connection.execute(
            update(people_table)
            .where(people_table.c.organization_id == organization_id)
            .where(people_table.c.id == person_id)
            .values(removed_at=now)
        )


def _to_member(row: Row[tuple[object, ...]]) -> Member:
    return Member(
        id=row.id,
        organization_id=row.organization_id,
        name=row.name,
        email=row.email,
        role=Role(row.role),
        joined_at=row.joined_at,
        last_seen_at=row.last_seen_at,
    )

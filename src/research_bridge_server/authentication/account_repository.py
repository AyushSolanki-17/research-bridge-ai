"""Reads and writes the accounts that people sign in with."""

from datetime import datetime
from uuid import uuid4

from sqlalchemy import Connection, Row, func, insert, select, update

from research_bridge_server.authentication.models import AccountRecord
from research_bridge_server.database.tables.people import people_table


class AccountRepository:
    """Repository of accounts. An email address belongs to one account on the whole server."""

    def __init__(self, connection: Connection) -> None:
        self._connection = connection

    def count_people(self) -> int:
        """Return how many active people have accounts."""
        count = self._connection.execute(
            select(func.count())
            .select_from(people_table)
            .where(people_table.c.removed_at.is_(None))
        ).scalar_one()
        return int(count)

    def find_person_by_email(self, email: str) -> AccountRecord | None:
        """Find an active person by normalized email address."""
        row = self._connection.execute(
            select(people_table)
            .where(people_table.c.email == email)
            .where(people_table.c.removed_at.is_(None))
        ).first()
        return None if row is None else _to_account(row)

    def find_person_by_id(self, person_id: str) -> AccountRecord | None:
        """Find an active person by ID."""
        row = self._connection.execute(
            select(people_table)
            .where(people_table.c.id == person_id)
            .where(people_table.c.removed_at.is_(None))
        ).first()
        return None if row is None else _to_account(row)

    def lock_person(self, person_id: str) -> AccountRecord | None:
        """Return an active person as saved now. Nobody else can change them until we are done."""
        row = self._connection.execute(
            select(people_table)
            .where(people_table.c.id == person_id)
            .where(people_table.c.removed_at.is_(None))
            .with_for_update()
        ).first()
        return None if row is None else _to_account(row)

    def email_exists(self, email: str) -> bool:
        """Return whether any account already uses this email address."""
        row = self._connection.execute(
            select(people_table.c.id).where(people_table.c.email == email)
        ).first()
        return row is not None

    def find_removed_person(self, organization_id: str, email: str) -> AccountRecord | None:
        """Find a removed person of one organization by email address."""
        row = self._connection.execute(
            select(people_table)
            .where(people_table.c.organization_id == organization_id)
            .where(people_table.c.email == email)
            .where(people_table.c.removed_at.is_not(None))
        ).first()
        return None if row is None else _to_account(row)

    def create_person(
        self,
        *,
        organization_id: str,
        name: str,
        email: str,
        password_hash: str,
        role: str,
        now: datetime,
    ) -> AccountRecord:
        """Insert a new person record."""
        person_id = uuid4().hex
        self._connection.execute(
            insert(people_table).values(
                id=person_id,
                organization_id=organization_id,
                name=name,
                email=email,
                password_hash=password_hash,
                role=role,
                joined_at=now,
                last_seen_at=now,
            )
        )
        return AccountRecord(
            id=person_id,
            organization_id=organization_id,
            name=name,
            email=email,
            password_hash=password_hash,
            role=role,
        )

    def restore_person(
        self, person_id: str, *, name: str, password_hash: str, role: str, now: datetime
    ) -> None:
        """Let a removed person back in with what they were invited with now."""
        self._connection.execute(
            update(people_table)
            .where(people_table.c.id == person_id)
            .values(
                name=name,
                password_hash=password_hash,
                role=role,
                removed_at=None,
                last_seen_at=now,
            )
        )

    def update_password_hash(self, person_id: str, password_hash: str) -> None:
        """Replace a person's stored password hash."""
        self._connection.execute(
            update(people_table)
            .where(people_table.c.id == person_id)
            .values(password_hash=password_hash)
        )

    def touch_person(self, person_id: str, now: datetime) -> None:
        """Record when the person was last seen."""
        self._connection.execute(
            update(people_table).where(people_table.c.id == person_id).values(last_seen_at=now)
        )


def _to_account(row: Row[tuple[object, ...]]) -> AccountRecord:
    return AccountRecord(
        id=row.id,
        organization_id=row.organization_id,
        name=row.name,
        email=row.email,
        password_hash=row.password_hash,
        role=row.role,
    )

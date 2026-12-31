"""Reads and writes sessions. It stores only the hash of a session's token."""

from collections.abc import Sequence
from datetime import datetime
from uuid import uuid4

from sqlalchemy import Connection, Row, delete, insert, select, update

from research_bridge_server.authentication.models import SessionRecord
from research_bridge_server.core.identity import Person
from research_bridge_server.database.tables.authentication import sessions_table
from research_bridge_server.database.tables.people import people_table


class SessionRepository:
    """Repository of sessions."""

    def __init__(self, connection: Connection) -> None:
        self._connection = connection

    def create_session(
        self,
        *,
        person_id: str,
        token_hash: str,
        now: datetime,
        expires_at: datetime,
    ) -> None:
        """Insert a new session row storing only the SHA-256 token hash."""
        self._connection.execute(
            insert(sessions_table).values(
                id=uuid4().hex,
                person_id=person_id,
                token_hash=token_hash,
                created_at=now,
                last_seen_at=now,
                expires_at=expires_at,
            )
        )

    def find_session_by_token_hash(self, token_hash: str) -> tuple[SessionRecord, Person] | None:
        """Find a session and its active person by token hash."""
        row = self._connection.execute(
            select(
                sessions_table,
                people_table.c.organization_id,
                people_table.c.name,
                people_table.c.role,
            )
            .join(people_table, people_table.c.id == sessions_table.c.person_id)
            .where(sessions_table.c.token_hash == token_hash)
            .where(people_table.c.removed_at.is_(None))
        ).first()
        if row is None:
            return None
        person = Person(row.person_id, row.organization_id, row.name, row.role)
        return _to_session(row), person

    def touch_session(self, session_id: str, now: datetime) -> None:
        """Update the session's last_seen_at timestamp."""
        self._connection.execute(
            update(sessions_table).where(sessions_table.c.id == session_id).values(last_seen_at=now)
        )

    def delete_session_by_token_hash(self, token_hash: str) -> None:
        """Delete a single session by its token hash."""
        self._connection.execute(
            delete(sessions_table).where(sessions_table.c.token_hash == token_hash)
        )

    def delete_other_sessions(self, person_id: str, keep_session_id: str) -> int:
        """Delete every session for a person except the given one."""
        result = self._connection.execute(
            delete(sessions_table)
            .where(sessions_table.c.person_id == person_id)
            .where(sessions_table.c.id != keep_session_id)
        )
        return int(result.rowcount or 0)

    def delete_all_sessions(self, person_id: str) -> int:
        """Delete every session for a person."""
        result = self._connection.execute(
            delete(sessions_table).where(sessions_table.c.person_id == person_id)
        )
        return int(result.rowcount or 0)

    def list_sessions(self, person_id: str) -> Sequence[SessionRecord]:
        """List a person's sessions, newest first."""
        rows = self._connection.execute(
            select(sessions_table)
            .where(sessions_table.c.person_id == person_id)
            .order_by(sessions_table.c.last_seen_at.desc())
        )
        return [_to_session(row) for row in rows]


def _to_session(row: Row[tuple[object, ...]]) -> SessionRecord:
    return SessionRecord(
        id=row.id,
        person_id=row.person_id,
        created_at=row.created_at,
        last_seen_at=row.last_seen_at,
        expires_at=row.expires_at,
    )

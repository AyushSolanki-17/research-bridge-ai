"""Reads and writes setup codes, failed sign-ins and password reset links."""

from datetime import datetime
from uuid import uuid4

from sqlalchemy import Connection, delete, func, insert, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert

from research_bridge_server.authentication.models import PasswordResetRecord, SetupState
from research_bridge_server.database.tables.authentication import (
    login_failures_table,
    password_resets_table,
    setup_state_table,
)


class CredentialRepository:
    """Repository of what proves who somebody is, besides the password."""

    def __init__(self, connection: Connection) -> None:
        self._connection = connection

    def get_setup_state(self) -> SetupState | None:
        """Return the setup row if it exists."""
        row = self._connection.execute(
            select(setup_state_table).where(setup_state_table.c.id == 1)
        ).first()
        if row is None:
            return None
        return SetupState(code_hash=row.code_hash, used_at=row.used_at)

    def save_setup_code_hash(self, code_hash: str) -> None:
        """Store or replace the unused setup code hash."""
        statement = pg_insert(setup_state_table).values(id=1, code_hash=code_hash, used_at=None)
        statement = statement.on_conflict_do_update(
            index_elements=[setup_state_table.c.id],
            set_={"code_hash": code_hash, "used_at": None},
        )
        self._connection.execute(statement)

    def mark_setup_used(self, now: datetime) -> None:
        """Mark the one-time setup code as used."""
        self._connection.execute(
            update(setup_state_table).where(setup_state_table.c.id == 1).values(used_at=now)
        )

    def count_recent_failures(
        self, client_ip: str, email_key: str, since: datetime
    ) -> tuple[int, int]:
        """Count recent login failures by IP address and by account key."""
        ip_count = self._connection.execute(
            select(func.count())
            .select_from(login_failures_table)
            .where(login_failures_table.c.client_ip == client_ip)
            .where(login_failures_table.c.failed_at >= since)
        ).scalar_one()
        email_count = self._connection.execute(
            select(func.count())
            .select_from(login_failures_table)
            .where(login_failures_table.c.email_key == email_key)
            .where(login_failures_table.c.failed_at >= since)
        ).scalar_one()
        return int(ip_count), int(email_count)

    def record_failure(self, client_ip: str, email_key: str, now: datetime) -> None:
        """Record one failed login attempt without storing the email address."""
        self._connection.execute(
            insert(login_failures_table).values(
                client_ip=client_ip,
                email_key=email_key,
                failed_at=now,
            )
        )

    def forget_failures_before(self, moment: datetime) -> None:
        """Delete failed attempts that no longer count."""
        self._connection.execute(
            delete(login_failures_table).where(login_failures_table.c.failed_at < moment)
        )

    def create_password_reset(
        self,
        *,
        person_id: str,
        token_hash: str,
        now: datetime,
        expires_at: datetime,
    ) -> None:
        """Save a one-time password reset token hash."""
        self._connection.execute(
            insert(password_resets_table).values(
                id=uuid4().hex,
                person_id=person_id,
                token_hash=token_hash,
                created_at=now,
                expires_at=expires_at,
                used_at=None,
            )
        )

    def find_password_reset(self, token_hash: str) -> PasswordResetRecord | None:
        """Find a password reset record by token hash."""
        row = self._connection.execute(
            select(password_resets_table).where(password_resets_table.c.token_hash == token_hash)
        ).first()
        if row is None:
            return None
        return PasswordResetRecord(
            id=row.id,
            person_id=row.person_id,
            expires_at=row.expires_at,
            used_at=row.used_at,
        )

    def end_password_resets(self, person_id: str, now: datetime) -> None:
        """Mark every open reset link of a person as used."""
        self._connection.execute(
            update(password_resets_table)
            .where(password_resets_table.c.person_id == person_id)
            .where(password_resets_table.c.used_at.is_(None))
            .values(used_at=now)
        )

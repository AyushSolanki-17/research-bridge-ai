"""Database tables and queries for people, sessions, setup, limits and password resets."""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from uuid import uuid4

from sqlalchemy import (
    BigInteger,
    Column,
    Connection,
    DateTime,
    Integer,
    MetaData,
    Table,
    Text,
    delete,
    func,
    insert,
    select,
    update,
)
from sqlalchemy.dialects.postgresql import insert as pg_insert

_metadata = MetaData()
_ACCOUNTS_LOCK = 0x52420001
"""Names our PostgreSQL advisory lock. Any number that nothing else in the database uses."""

people_table = Table(
    "people",
    _metadata,
    Column("id", Text, primary_key=True),
    Column("organization_id", Text, nullable=False),
    Column("name", Text, nullable=False),
    Column("email", Text, nullable=False),
    Column("password_hash", Text, nullable=False),
    Column("role", Text, nullable=False),
    Column("joined_at", DateTime(timezone=True), nullable=False),
    Column("last_seen_at", DateTime(timezone=True)),
    Column("removed_at", DateTime(timezone=True)),
)

invitations_table = Table(
    "invitations",
    _metadata,
    Column("id", Text, primary_key=True),
    Column("organization_id", Text, nullable=False),
    Column("name", Text, nullable=False),
    Column("role", Text, nullable=False),
    Column("token_hash", Text, nullable=False),
    Column("created_by", Text, nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("expires_at", DateTime(timezone=True), nullable=False),
    Column("used_at", DateTime(timezone=True)),
    Column("cancelled_at", DateTime(timezone=True)),
)

sessions_table = Table(
    "sessions",
    _metadata,
    Column("id", Text, primary_key=True),
    Column("person_id", Text, nullable=False),
    Column("token_hash", Text, nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("last_seen_at", DateTime(timezone=True), nullable=False),
    Column("expires_at", DateTime(timezone=True), nullable=False),
)

setup_state_table = Table(
    "setup_state",
    _metadata,
    Column("id", Integer, primary_key=True),
    Column("code_hash", Text, nullable=False),
    Column("used_at", DateTime(timezone=True)),
)

login_failures_table = Table(
    "login_failures",
    _metadata,
    Column("id", BigInteger, primary_key=True),
    Column("client_ip", Text, nullable=False),
    Column("email_key", Text, nullable=False),
    Column("failed_at", DateTime(timezone=True), nullable=False),
)

password_resets_table = Table(
    "password_resets",
    _metadata,
    Column("id", Text, primary_key=True),
    Column("person_id", Text, nullable=False),
    Column("token_hash", Text, nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("expires_at", DateTime(timezone=True), nullable=False),
    Column("used_at", DateTime(timezone=True)),
)


@dataclass(frozen=True, slots=True)
class AccountRecord:
    """A stored person record including the password hash for authentication."""

    id: str
    organization_id: str
    name: str
    email: str
    password_hash: str
    role: str
    joined_at: datetime
    last_seen_at: datetime | None
    removed_at: datetime | None = None


@dataclass(frozen=True, slots=True)
class InvitationRecord:
    """A stored invitation link record."""

    id: str
    organization_id: str
    name: str
    role: str
    created_by: str
    created_at: datetime
    expires_at: datetime
    used_at: datetime | None
    cancelled_at: datetime | None


@dataclass(frozen=True, slots=True)
class SessionRecord:
    """A stored session joined with its owner."""

    id: str
    person_id: str
    created_at: datetime
    last_seen_at: datetime
    expires_at: datetime


@dataclass(frozen=True, slots=True)
class SetupState:
    """The one-time setup code record."""

    code_hash: str
    used_at: datetime | None


@dataclass(frozen=True, slots=True)
class PasswordResetRecord:
    """A stored password reset token record."""

    id: str
    person_id: str
    expires_at: datetime
    used_at: datetime | None


class AccountsStore:
    """Repository for authentication and session records."""

    def __init__(self, connection: Connection) -> None:
        self._connection = connection

    def lock_accounts(self) -> None:
        """Wait until no other request is changing accounts, until this transaction ends.

        A rule that first counts or reads and then writes must not run twice at the same time.
        """
        self._connection.execute(select(func.pg_advisory_xact_lock(_ACCOUNTS_LOCK)))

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
        if row is None:
            return None
        return _to_account(row)

    def find_person_by_id(self, person_id: str) -> AccountRecord | None:
        """Find an active person by ID."""
        row = self._connection.execute(
            select(people_table)
            .where(people_table.c.id == person_id)
            .where(people_table.c.removed_at.is_(None))
        ).first()
        if row is None:
            return None
        return _to_account(row)

    def find_person_in_organization(
        self, organization_id: str, person_id: str
    ) -> AccountRecord | None:
        """Find an active person within one organization."""
        row = self._connection.execute(
            select(people_table)
            .where(people_table.c.organization_id == organization_id)
            .where(people_table.c.id == person_id)
            .where(people_table.c.removed_at.is_(None))
        ).first()
        if row is None:
            return None
        return _to_account(row)

    def list_people(self, organization_id: str) -> Sequence[AccountRecord]:
        """List active people in an organization, by join time."""
        rows = self._connection.execute(
            select(people_table)
            .where(people_table.c.organization_id == organization_id)
            .where(people_table.c.removed_at.is_(None))
            .order_by(people_table.c.joined_at.asc(), people_table.c.name.asc())
        )
        return [_to_account(row) for row in rows]

    def names_by_ids(self, organization_id: str, person_ids: Sequence[str]) -> dict[str, str]:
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
            .where(people_table.c.role == "owner")
            .where(people_table.c.removed_at.is_(None))
        ).scalar_one()
        return int(count)

    def update_person_role(self, organization_id: str, person_id: str, role: str) -> None:
        """Change a person's role within an organization."""
        self._connection.execute(
            update(people_table)
            .where(people_table.c.organization_id == organization_id)
            .where(people_table.c.id == person_id)
            .values(role=role)
        )

    def mark_person_removed(self, organization_id: str, person_id: str, now: datetime) -> None:
        """Soft-remove a person so their work and history remain intact."""
        self._connection.execute(
            update(people_table)
            .where(people_table.c.organization_id == organization_id)
            .where(people_table.c.id == person_id)
            .values(removed_at=now)
        )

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
            joined_at=now,
            last_seen_at=now,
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

    def create_session(
        self,
        *,
        person_id: str,
        token_hash: str,
        now: datetime,
        expires_at: datetime,
    ) -> SessionRecord:
        """Insert a new session row storing only the SHA-256 token hash."""
        session_id = uuid4().hex
        self._connection.execute(
            insert(sessions_table).values(
                id=session_id,
                person_id=person_id,
                token_hash=token_hash,
                created_at=now,
                last_seen_at=now,
                expires_at=expires_at,
            )
        )
        return SessionRecord(
            id=session_id,
            person_id=person_id,
            created_at=now,
            last_seen_at=now,
            expires_at=expires_at,
        )

    def find_session_by_token_hash(
        self, token_hash: str
    ) -> tuple[SessionRecord, AccountRecord] | None:
        """Find a session and its active person by token hash."""
        row = self._connection.execute(
            select(sessions_table, people_table)
            .join(people_table, people_table.c.id == sessions_table.c.person_id)
            .where(sessions_table.c.token_hash == token_hash)
            .where(people_table.c.removed_at.is_(None))
        ).first()
        if row is None:
            return None
        session = SessionRecord(
            id=row.id,
            person_id=row.person_id,
            created_at=row.created_at,
            last_seen_at=row.last_seen_at,
            expires_at=row.expires_at,
        )
        person = AccountRecord(
            id=row.id_1,
            organization_id=row.organization_id,
            name=row.name,
            email=row.email,
            password_hash=row.password_hash,
            role=row.role,
            joined_at=row.joined_at,
            last_seen_at=row.last_seen_at_1,
            removed_at=row.removed_at,
        )
        return session, person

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
        return [
            SessionRecord(
                id=row.id,
                person_id=row.person_id,
                created_at=row.created_at,
                last_seen_at=row.last_seen_at,
                expires_at=row.expires_at,
            )
            for row in rows
        ]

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

    def cancel_invitations_by(self, person_id: str, now: datetime) -> None:
        """Cancel every unused invitation that this person made."""
        self._connection.execute(
            update(invitations_table)
            .where(invitations_table.c.created_by == person_id)
            .where(invitations_table.c.used_at.is_(None))
            .where(invitations_table.c.cancelled_at.is_(None))
            .values(cancelled_at=now)
        )

    def create_invitation(self, invitation: InvitationRecord, token_hash: str) -> InvitationRecord:
        """Save a new invitation storing only the SHA-256 hash of its token."""
        invitation_id = uuid4().hex
        self._connection.execute(
            insert(invitations_table).values(
                id=invitation_id,
                organization_id=invitation.organization_id,
                name=invitation.name,
                role=invitation.role,
                token_hash=token_hash,
                created_by=invitation.created_by,
                created_at=invitation.created_at,
                expires_at=invitation.expires_at,
                used_at=None,
                cancelled_at=None,
            )
        )
        return InvitationRecord(
            id=invitation_id,
            organization_id=invitation.organization_id,
            name=invitation.name,
            role=invitation.role,
            created_by=invitation.created_by,
            created_at=invitation.created_at,
            expires_at=invitation.expires_at,
            used_at=None,
            cancelled_at=None,
        )

    def list_invitations(self, organization_id: str, now: datetime) -> Sequence[InvitationRecord]:
        """List open (unused, uncancelled, unexpired) invitations for an organization."""
        rows = self._connection.execute(
            select(invitations_table)
            .where(invitations_table.c.organization_id == organization_id)
            .where(invitations_table.c.used_at.is_(None))
            .where(invitations_table.c.cancelled_at.is_(None))
            .where(invitations_table.c.expires_at > now)
            .order_by(invitations_table.c.created_at.desc())
        )
        return [_to_invitation(row) for row in rows]

    def find_invitation_by_id(
        self, organization_id: str, invitation_id: str
    ) -> InvitationRecord | None:
        """Find an invitation by ID within an organization."""
        row = self._connection.execute(
            select(invitations_table)
            .where(invitations_table.c.organization_id == organization_id)
            .where(invitations_table.c.id == invitation_id)
        ).first()
        if row is None:
            return None
        return _to_invitation(row)

    def find_invitation_by_token_hash(self, token_hash: str) -> InvitationRecord | None:
        """Find an invitation by its token hash."""
        row = self._connection.execute(
            select(invitations_table).where(invitations_table.c.token_hash == token_hash)
        ).first()
        if row is None:
            return None
        return _to_invitation(row)

    def mark_invitation_used(self, invitation_id: str, now: datetime) -> None:
        """Mark an invitation as used."""
        self._connection.execute(
            update(invitations_table)
            .where(invitations_table.c.id == invitation_id)
            .values(used_at=now)
        )

    def mark_invitation_cancelled(
        self, organization_id: str, invitation_id: str, now: datetime
    ) -> None:
        """Cancel an invitation."""
        self._connection.execute(
            update(invitations_table)
            .where(invitations_table.c.organization_id == organization_id)
            .where(invitations_table.c.id == invitation_id)
            .values(cancelled_at=now)
        )


def _to_account(row: object) -> AccountRecord:
    return AccountRecord(
        id=row.id,  # type: ignore[attr-defined]
        organization_id=row.organization_id,  # type: ignore[attr-defined]
        name=row.name,  # type: ignore[attr-defined]
        email=row.email,  # type: ignore[attr-defined]
        password_hash=row.password_hash,  # type: ignore[attr-defined]
        role=row.role,  # type: ignore[attr-defined]
        joined_at=row.joined_at,  # type: ignore[attr-defined]
        last_seen_at=row.last_seen_at,  # type: ignore[attr-defined]
        removed_at=row.removed_at,  # type: ignore[attr-defined]
    )


def _to_invitation(row: object) -> InvitationRecord:
    return InvitationRecord(
        id=row.id,  # type: ignore[attr-defined]
        organization_id=row.organization_id,  # type: ignore[attr-defined]
        name=row.name,  # type: ignore[attr-defined]
        role=row.role,  # type: ignore[attr-defined]
        created_by=row.created_by,  # type: ignore[attr-defined]
        created_at=row.created_at,  # type: ignore[attr-defined]
        expires_at=row.expires_at,  # type: ignore[attr-defined]
        used_at=row.used_at,  # type: ignore[attr-defined]
        cancelled_at=row.cancelled_at,  # type: ignore[attr-defined]
    )

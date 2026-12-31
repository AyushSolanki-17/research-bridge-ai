"""Accounts and sessions, without the secrets that people type."""

from dataclasses import dataclass
from datetime import datetime, timedelta

from research_bridge_server.core.exceptions import InvalidInputError
from research_bridge_server.core.identity import Person

SESSION_MAX_AGE = timedelta(days=30)
SESSION_IDLE_TIMEOUT = timedelta(days=7)
MAX_EMAIL_LENGTH = 254


@dataclass(frozen=True, slots=True)
class AccountRecord:
    """What signing in needs to know about a person. Only this folder reads the password hash."""

    id: str
    organization_id: str
    name: str
    email: str
    password_hash: str
    role: str

    def to_person(self) -> Person:
        """Return who this is, without the password hash."""
        return Person(self.id, self.organization_id, self.name, self.role)


@dataclass(frozen=True, slots=True)
class SessionRecord:
    """A stored session joined with its owner."""

    id: str
    person_id: str
    created_at: datetime
    last_seen_at: datetime
    expires_at: datetime

    def is_expired(self, now: datetime) -> bool:
        """Whether it is too old, or has not been used for too long."""
        return now >= self.expires_at or now >= self.last_seen_at + SESSION_IDLE_TIMEOUT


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


@dataclass(frozen=True, slots=True)
class SignInResult:
    """The signed-in person and the raw session token to place in a cookie."""

    person: Person
    session_token: str


def normalize_email(email: str) -> str:
    """Trim and lowercase an email address."""
    cleaned = email.strip().lower()
    if not cleaned or "@" not in cleaned or len(cleaned) > MAX_EMAIL_LENGTH:
        raise InvalidInputError("Enter a valid email address.")
    return cleaned

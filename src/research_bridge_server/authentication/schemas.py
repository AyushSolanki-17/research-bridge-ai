"""Requests and responses of authentication."""

from datetime import datetime

from pydantic import BaseModel

from research_bridge_server.authentication.models import SessionRecord
from research_bridge_server.core.identity import Person
from research_bridge_server.core.schemas import STRICT, Name, Secret


class PersonSummaryResponse(BaseModel):
    """Safe person details returned to the browser."""

    id: str
    name: str
    role: str

    @classmethod
    def of(cls, person: Person) -> "PersonSummaryResponse":
        """Build a summary from a Person."""
        return cls(id=person.id, name=person.name, role=person.role)


class SessionResponse(BaseModel):
    """The current session state."""

    mode: str
    person: PersonSummaryResponse | None
    needs_setup: bool


class SetUpRequest(BaseModel):
    """First-time owner account setup."""

    model_config = STRICT

    name: Name
    email: Secret
    password: Secret
    setup_code: Secret


class SignInRequest(BaseModel):
    """Email and password sign-in."""

    model_config = STRICT

    email: Secret
    password: Secret


class ChangePasswordRequest(BaseModel):
    """Change the signed-in person's password."""

    model_config = STRICT

    old: Secret
    new: Secret


class ResetPasswordRequest(BaseModel):
    """Set a new password using a one-time reset token."""

    model_config = STRICT

    token: Secret
    password: Secret


class SessionItemResponse(BaseModel):
    """One active session shown in the person's session list."""

    id: str
    created_at: datetime
    last_seen_at: datetime
    expires_at: datetime
    current: bool

    @classmethod
    def of(cls, record: SessionRecord, current_id: str | None) -> "SessionItemResponse":
        """Build a session list item."""
        return cls(
            id=record.id,
            created_at=record.created_at,
            last_seen_at=record.last_seen_at,
            expires_at=record.expires_at,
            current=record.id == current_id,
        )


class RemovedSessionsResponse(BaseModel):
    """How many other sessions were ended."""

    removed: int

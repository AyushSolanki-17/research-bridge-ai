"""Requests and responses of people."""

from datetime import datetime

from pydantic import BaseModel

from research_bridge_server.core.schemas import STRICT
from research_bridge_server.people.models import Member, Role


class PersonResponse(BaseModel):
    """A person in the organization. Email is visible only to owners."""

    id: str
    name: str
    email: str | None
    role: Role
    joined_at: datetime
    last_seen_at: datetime | None

    @classmethod
    def of(cls, record: Member, *, show_email: bool) -> "PersonResponse":
        """Build a person answer, hiding email from non-owners."""
        return cls(
            id=record.id,
            name=record.name,
            email=record.email if show_email else None,
            role=record.role,
            joined_at=record.joined_at,
            last_seen_at=record.last_seen_at,
        )


class ChangeRoleRequest(BaseModel):
    """Change a person's role."""

    model_config = STRICT

    role: Role

"""Requests and responses of invitations."""

from datetime import datetime

from pydantic import BaseModel

from research_bridge_server.core.schemas import STRICT, Name, Secret
from research_bridge_server.invitations.models import InvitationRecord
from research_bridge_server.people.models import Role


class CreateInvitationRequest(BaseModel):
    """Create a new invitation link."""

    model_config = STRICT

    name: Name
    role: Role = Role.MEMBER


class InvitationResponse(BaseModel):
    """An open invitation."""

    id: str
    name: str
    role: Role
    created_at: datetime
    expires_at: datetime

    @classmethod
    def of(cls, record: InvitationRecord) -> "InvitationResponse":
        """Build an invitation list item."""
        return cls(
            id=record.id,
            name=record.name,
            role=Role(record.role),
            created_at=record.created_at,
            expires_at=record.expires_at,
        )


class CreatedInvitationResponse(InvitationResponse):
    """A newly created invitation including the one-time link to copy."""

    token: str
    link: str


class OpenInvitationResponse(BaseModel):
    """What an invited person sees before accepting."""

    name: str
    role: Role
    expires_at: datetime


class AcceptInvitationRequest(BaseModel):
    """Details provided when accepting an invitation."""

    model_config = STRICT

    email: Secret
    password: Secret

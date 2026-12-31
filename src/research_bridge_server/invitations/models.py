"""An invitation and its one-time link."""

from dataclasses import dataclass
from datetime import datetime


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
class CreatedInvitation:
    """A newly created invitation and its raw one-time token."""

    invitation: InvitationRecord
    token: str

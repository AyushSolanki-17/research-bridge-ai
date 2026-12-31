"""A person of an organization, as others see them."""

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum


class Role(StrEnum):
    """The two roles on a server-mode workspace."""

    OWNER = "owner"
    MEMBER = "member"


@dataclass(frozen=True, slots=True)
class Member:
    """A person who can use the organization's records."""

    id: str
    organization_id: str
    name: str
    email: str
    role: Role
    joined_at: datetime
    last_seen_at: datetime | None

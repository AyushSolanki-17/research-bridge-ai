"""Who an agent is, and the connection that lets it in."""

from dataclasses import dataclass
from datetime import datetime

from research_bridge_server.core.identity import Person


@dataclass(frozen=True, slots=True)
class AgentCaller:
    """Who is calling the MCP endpoint. None allowed_project_ids means all org projects."""

    person: Person
    connection_id: str | None = None
    allowed_project_ids: frozenset[str] | None = None

    def can_see_project(self, project_id: str) -> bool:
        """Whether this caller is allowed to access the given project."""
        if self.allowed_project_ids is None:
            return True
        return project_id in self.allowed_project_ids


@dataclass(frozen=True, slots=True)
class AgentConnection:
    """A token-based connection that lets an agent reach selected projects."""

    id: str
    organization_id: str
    name: str
    project_ids: tuple[str, ...]
    expires_at: datetime
    revoked_at: datetime | None
    last_seen_at: datetime | None
    created_by: str
    created_at: datetime

    def is_usable(self, now: datetime) -> bool:
        """Whether its token still lets an agent in."""
        return self.revoked_at is None and self.expires_at > now

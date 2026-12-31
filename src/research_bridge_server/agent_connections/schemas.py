"""What a connection route receives and answers."""

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from research_bridge_server.agent_connections.models import AgentConnection


class CreateConnectionBody(BaseModel):
    """Input to create a new agent connection token."""

    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=200)
    project_ids: list[str] = Field(min_length=1)
    expires_at: datetime


class ConnectionAnswer(BaseModel):
    """An agent connection without its secret token."""

    id: str
    name: str
    project_ids: list[str]
    expires_at: datetime
    revoked_at: datetime | None
    last_seen_at: datetime | None
    created_at: datetime

    @classmethod
    def from_model(cls, item: AgentConnection) -> "ConnectionAnswer":
        """Build from a domain model."""
        return cls(
            id=item.id,
            name=item.name,
            project_ids=list(item.project_ids),
            expires_at=item.expires_at,
            revoked_at=item.revoked_at,
            last_seen_at=item.last_seen_at,
            created_at=item.created_at,
        )


class CreatedConnectionAnswer(ConnectionAnswer):
    """Returned once when a connection is created; includes the bearer token."""

    token: str

"""What a person can do with agent connections, and how an agent proves who it is."""

import logging
from collections.abc import Sequence
from datetime import datetime
from uuid import uuid4

from sqlalchemy import Connection

from research_bridge_server.agent_connections.exceptions import (
    AgentConnectionNotFound,
    AgentUnauthorized,
)
from research_bridge_server.agent_connections.models import AgentCaller, AgentConnection
from research_bridge_server.agent_connections.repository import (
    ConnectionRepository,
    find_connection_by_token_hash,
)
from research_bridge_server.core.exceptions import InvalidInputError
from research_bridge_server.core.identity import Person
from research_bridge_server.core.tokens import hash_token, new_token
from research_bridge_server.people.events import AccessReduced
from research_bridge_server.projects.service import ProjectService

logger = logging.getLogger(__name__)


class ConnectionService:
    """Agent connections of the person's organization, inside one transaction."""

    def __init__(
        self,
        connections: ConnectionRepository,
        projects: ProjectService,
        person: Person,
        now: datetime,
    ) -> None:
        self._connections = connections
        self._projects = projects
        self._person = person
        self._now = now

    def create(
        self, name: str, project_ids: Sequence[str], expires_at: datetime
    ) -> tuple[AgentConnection, str]:
        """Create a token-based agent connection scoped to the given projects."""
        cleaned_name = name.strip()
        if not cleaned_name:
            raise InvalidInputError("Give the agent connection a name.")
        if expires_at.tzinfo is None or expires_at.utcoffset() is None:
            raise InvalidInputError(
                "The connection end date must include a timezone offset (for example, ending in Z)."
            )
        if expires_at <= self._now:
            raise InvalidInputError("The connection end date must be in the future.")
        unique_projects = tuple(dict.fromkeys(project_ids))
        if not unique_projects:
            raise InvalidInputError("Choose at least one project for this agent connection.")
        for project_id in unique_projects:
            self._projects.find(project_id)
        token = new_token()
        item = AgentConnection(
            id=str(uuid4()),
            organization_id=self._person.organization_id,
            name=cleaned_name,
            project_ids=unique_projects,
            expires_at=expires_at,
            revoked_at=None,
            last_seen_at=None,
            created_by=self._person.id,
            created_at=self._now,
        )
        self._connections.add(item, hash_token(token))
        logger.info(
            "agent connection created",
            extra={"connection_id": item.id, "by": self._person.id},
        )
        return item, token

    def test(self, connection_id: str) -> dict[str, object]:
        """Report whether an agent using this connection has ever called the server."""
        found = self._find(connection_id)
        if found.revoked_at is not None:
            message = "This connection was cancelled."
        elif found.expires_at <= self._now:
            message = "This connection has expired."
        elif found.last_seen_at is None:
            message = "This agent has never called the server yet."
        else:
            message = f"Last called at {found.last_seen_at.isoformat()}."
        return {
            "id": found.id,
            "name": found.name,
            "connected": found.last_seen_at is not None and found.is_usable(self._now),
            "last_seen_at": found.last_seen_at.isoformat() if found.last_seen_at else None,
            "message": message,
        }

    def list_all(self) -> list[AgentConnection]:
        """List all agent connections in this organization."""
        return self._connections.list_all()

    def revoke(self, connection_id: str) -> None:
        """Cancel an agent connection so its token stops working immediately."""
        self._find(connection_id)
        self._connections.revoke(connection_id, self._now)
        logger.info(
            "agent connection cancelled",
            extra={"connection_id": connection_id, "by": self._person.id},
        )

    def _find(self, connection_id: str) -> AgentConnection:
        found = self._connections.find(connection_id)
        if found is None:
            raise AgentConnectionNotFound(
                "There is no such agent connection. It may be in another organization."
            )
        return found


def authenticate_agent_token(connection: Connection, raw_token: str, now: datetime) -> AgentCaller:
    """Validate an agent bearer token and return the caller it represents."""
    if not raw_token:
        raise AgentUnauthorized("An agent token is required to call /mcp in server mode.")
    found = find_connection_by_token_hash(connection, hash_token(raw_token))
    if found is None:
        raise AgentUnauthorized("This agent token is not recognized.")
    if found.revoked_at is not None:
        raise AgentUnauthorized("This agent token was cancelled and can no longer be used.")
    if found.expires_at <= now:
        raise AgentUnauthorized("This agent token has expired. Create a new connection.")
    ConnectionRepository(connection, found.organization_id).record_use(found.id, now)
    person = Person(
        id=f"agent-connection:{found.id}",
        organization_id=found.organization_id,
        name=found.name,
        role="member",
    )
    return AgentCaller(
        person=person,
        connection_id=found.id,
        allowed_project_ids=frozenset(found.project_ids),
    )


def revoke_tokens_of(connection: Connection, event: AccessReduced) -> None:
    """Listener: the agent tokens of a removed person end with their access."""
    if event.is_removed:
        ConnectionRepository(connection, event.organization_id).revoke_made_by(
            event.person_id, event.at
        )

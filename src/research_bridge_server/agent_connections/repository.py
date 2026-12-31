"""Reads and writes agent connections."""

from datetime import datetime

from sqlalchemy import Connection, insert, select, update
from sqlalchemy.engine import RowMapping

from research_bridge_server.agent_connections.models import AgentConnection
from research_bridge_server.database.tables.agent_connections import agent_connections_table


class ConnectionRepository:
    """Agent connections of one organization."""

    def __init__(self, connection: Connection, organization_id: str) -> None:
        self._conn = connection
        self._org = organization_id

    def add(self, item: AgentConnection, token_hash: str) -> None:
        """Save a new agent connection."""
        self._conn.execute(
            insert(agent_connections_table).values(
                id=item.id,
                organization_id=self._org,
                name=item.name,
                token_hash=token_hash,
                project_ids=list(item.project_ids),
                expires_at=item.expires_at,
                revoked_at=item.revoked_at,
                last_seen_at=item.last_seen_at,
                created_by=item.created_by,
                created_at=item.created_at,
            )
        )

    def list_all(self) -> list[AgentConnection]:
        """List all connections for this organization, newest first."""
        rows = (
            self._conn.execute(
                select(agent_connections_table)
                .where(agent_connections_table.c.organization_id == self._org)
                .order_by(agent_connections_table.c.created_at.desc())
            )
            .mappings()
            .all()
        )
        return [_to_connection(row) for row in rows]

    def find(self, connection_id: str) -> AgentConnection | None:
        """Find one connection by ID within this organization."""
        row = (
            self._conn.execute(
                select(agent_connections_table).where(
                    agent_connections_table.c.organization_id == self._org,
                    agent_connections_table.c.id == connection_id,
                )
            )
            .mappings()
            .first()
        )
        return _to_connection(row) if row else None

    def revoke(self, connection_id: str, now: datetime) -> bool:
        """Mark a connection as revoked. Returns whether a row was updated."""
        result = self._conn.execute(
            update(agent_connections_table)
            .where(
                agent_connections_table.c.organization_id == self._org,
                agent_connections_table.c.id == connection_id,
                agent_connections_table.c.revoked_at.is_(None),
            )
            .values(revoked_at=now)
        )
        return bool(result.rowcount)

    def revoke_made_by(self, person_id: str, now: datetime) -> None:
        """Cancel every connection that one person made."""
        self._conn.execute(
            update(agent_connections_table)
            .where(
                agent_connections_table.c.organization_id == self._org,
                agent_connections_table.c.created_by == person_id,
                agent_connections_table.c.revoked_at.is_(None),
            )
            .values(revoked_at=now)
        )

    def record_use(self, connection_id: str, now: datetime) -> None:
        """Record when a connection was last used."""
        self._conn.execute(
            update(agent_connections_table)
            .where(
                agent_connections_table.c.organization_id == self._org,
                agent_connections_table.c.id == connection_id,
            )
            .values(last_seen_at=now)
        )


def find_connection_by_token_hash(
    connection: Connection, token_hash: str
) -> AgentConnection | None:
    """Look up an agent connection across organizations by its hashed bearer token."""
    row = (
        connection.execute(
            select(agent_connections_table).where(
                agent_connections_table.c.token_hash == token_hash
            )
        )
        .mappings()
        .first()
    )
    return _to_connection(row) if row else None


def _to_connection(row: RowMapping) -> AgentConnection:
    return AgentConnection(
        id=str(row["id"]),
        organization_id=str(row["organization_id"]),
        name=str(row["name"]),
        project_ids=tuple(str(pid) for pid in (row["project_ids"] or [])),
        expires_at=row["expires_at"],
        revoked_at=row["revoked_at"],
        last_seen_at=row["last_seen_at"],
        created_by=str(row["created_by"]),
        created_at=row["created_at"],
    )

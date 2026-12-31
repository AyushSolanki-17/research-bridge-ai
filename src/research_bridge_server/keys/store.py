"""Reads and writes script keys."""

from collections.abc import Sequence
from datetime import datetime
from typing import Any

from sqlalchemy import (
    Column,
    Connection,
    Date,
    DateTime,
    MetaData,
    Row,
    Table,
    Text,
    insert,
    select,
    update,
)

from research_bridge_server.keys.models import ScriptKey

_metadata = MetaData()

_keys = Table(
    "script_key",
    _metadata,
    Column("id", Text),
    Column("organization_id", Text),
    Column("project_id", Text),
    Column("name", Text),
    Column("key_hash", Text),
    Column("last_four", Text),
    Column("made_by", Text),
    Column("made_at", DateTime(timezone=True)),
    Column("ends_on", Date),
    Column("last_used_at", DateTime(timezone=True)),
    Column("last_used_from", Text),
    Column("cancelled_at", DateTime(timezone=True)),
)


def _to_model(row: Row[Any]) -> ScriptKey:
    return ScriptKey(
        id=row.id,
        organization_id=row.organization_id,
        project_id=row.project_id,
        name=row.name,
        last_four=row.last_four,
        made_by=row.made_by,
        made_at=row.made_at,
        ends_on=row.ends_on,
        last_used_at=row.last_used_at,
        last_used_from=row.last_used_from,
        cancelled_at=row.cancelled_at,
    )


class ScriptKeyStore:
    """Repository of script keys, scoped to one organization."""

    def __init__(self, connection: Connection, organization_id: str) -> None:
        self._connection = connection
        self._organization_id = organization_id

    def list_for_project(self, project_id: str) -> Sequence[ScriptKey]:
        """Return active script keys for a project, newest first."""
        rows = self._connection.execute(
            select(_keys)
            .where(_keys.c.organization_id == self._organization_id)
            .where(_keys.c.project_id == project_id)
            .where(_keys.c.cancelled_at.is_(None))
            .order_by(_keys.c.made_at.desc(), _keys.c.id.desc())
        ).all()
        return [_to_model(row) for row in rows]

    def find(self, key_id: str) -> ScriptKey | None:
        """Return one script key in this organization, or None."""
        row = self._connection.execute(
            select(_keys)
            .where(_keys.c.organization_id == self._organization_id)
            .where(_keys.c.id == key_id)
        ).first()
        return _to_model(row) if row is not None else None

    def add(self, key: ScriptKey, key_hash: str) -> None:
        """Insert a new script key row. Only the SHA-256 hash is stored."""
        self._connection.execute(
            insert(_keys).values(
                id=key.id,
                organization_id=self._organization_id,
                project_id=key.project_id,
                name=key.name,
                key_hash=key_hash,
                last_four=key.last_four,
                made_by=key.made_by,
                made_at=key.made_at,
                ends_on=key.ends_on,
            )
        )

    def cancel(self, key_id: str, at: datetime) -> bool:
        """Mark a script key cancelled so it can no longer be used."""
        result = self._connection.execute(
            update(_keys)
            .where(_keys.c.organization_id == self._organization_id)
            .where(_keys.c.id == key_id)
            .where(_keys.c.cancelled_at.is_(None))
            .values(cancelled_at=at)
            .returning(_keys.c.id)
        )
        return result.scalar() is not None


def find_key_by_hash(connection: Connection, key_hash: str) -> ScriptKey | None:
    """Find a script key by its SHA-256 hash across organizations."""
    row = connection.execute(select(_keys).where(_keys.c.key_hash == key_hash)).first()
    return _to_model(row) if row is not None else None


def touch_key_usage(
    connection: Connection, key_id: str, *, used_at: datetime, used_from: str | None
) -> None:
    """Record when and from where a script key was last used."""
    connection.execute(
        update(_keys)
        .where(_keys.c.id == key_id)
        .values(last_used_at=used_at, last_used_from=used_from)
    )

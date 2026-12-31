"""Reads and writes invitations. It stores only the hash of a link's token."""

from collections.abc import Sequence
from dataclasses import replace
from datetime import datetime
from uuid import uuid4

from sqlalchemy import Connection, Row, insert, select, update

from research_bridge_server.database.tables.invitations import invitations_table
from research_bridge_server.invitations.models import InvitationRecord


class InvitationRepository:
    """Repository of invitations."""

    def __init__(self, connection: Connection) -> None:
        self._connection = connection

    def cancel_all_by(self, person_id: str, now: datetime) -> None:
        """Cancel every unused invitation that this person made."""
        self._connection.execute(
            update(invitations_table)
            .where(invitations_table.c.created_by == person_id)
            .where(invitations_table.c.used_at.is_(None))
            .where(invitations_table.c.cancelled_at.is_(None))
            .values(cancelled_at=now)
        )

    def add(self, invitation: InvitationRecord, token_hash: str) -> InvitationRecord:
        """Save a new invitation storing only the SHA-256 hash of its token."""
        invitation_id = uuid4().hex
        self._connection.execute(
            insert(invitations_table).values(
                id=invitation_id,
                organization_id=invitation.organization_id,
                name=invitation.name,
                role=invitation.role,
                token_hash=token_hash,
                created_by=invitation.created_by,
                created_at=invitation.created_at,
                expires_at=invitation.expires_at,
                used_at=None,
                cancelled_at=None,
            )
        )
        return replace(invitation, id=invitation_id)

    def list_open(self, organization_id: str, now: datetime) -> Sequence[InvitationRecord]:
        """List open (unused, uncancelled, unexpired) invitations for an organization."""
        rows = self._connection.execute(
            select(invitations_table)
            .where(invitations_table.c.organization_id == organization_id)
            .where(invitations_table.c.used_at.is_(None))
            .where(invitations_table.c.cancelled_at.is_(None))
            .where(invitations_table.c.expires_at > now)
            .order_by(invitations_table.c.created_at.desc())
        )
        return [_to_invitation(row) for row in rows]

    def find(self, organization_id: str, invitation_id: str) -> InvitationRecord | None:
        """Find an invitation by ID within an organization."""
        row = self._connection.execute(
            select(invitations_table)
            .where(invitations_table.c.organization_id == organization_id)
            .where(invitations_table.c.id == invitation_id)
        ).first()
        return None if row is None else _to_invitation(row)

    def find_by_token_hash(self, token_hash: str) -> InvitationRecord | None:
        """Find an invitation by its token hash."""
        row = self._connection.execute(
            select(invitations_table).where(invitations_table.c.token_hash == token_hash)
        ).first()
        return None if row is None else _to_invitation(row)

    def mark_used(self, invitation_id: str, now: datetime) -> None:
        """Mark an invitation as used."""
        self._connection.execute(
            update(invitations_table)
            .where(invitations_table.c.id == invitation_id)
            .values(used_at=now)
        )

    def mark_cancelled(self, organization_id: str, invitation_id: str, now: datetime) -> None:
        """Cancel an invitation."""
        self._connection.execute(
            update(invitations_table)
            .where(invitations_table.c.organization_id == organization_id)
            .where(invitations_table.c.id == invitation_id)
            .values(cancelled_at=now)
        )


def _to_invitation(row: Row[tuple[object, ...]]) -> InvitationRecord:
    return InvitationRecord(
        id=row.id,
        organization_id=row.organization_id,
        name=row.name,
        role=row.role,
        created_by=row.created_by,
        created_at=row.created_at,
        expires_at=row.expires_at,
        used_at=row.used_at,
        cancelled_at=row.cancelled_at,
    )

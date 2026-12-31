"""One-time links that let a person join an organization for seven days."""

import logging
from collections.abc import Sequence
from datetime import datetime, timedelta

from sqlalchemy import Connection

from research_bridge_server.authentication.models import SignInResult
from research_bridge_server.authentication.service import AuthenticationService, NewAccount
from research_bridge_server.core.exceptions import ConflictError, NotFoundError
from research_bridge_server.core.identity import Person
from research_bridge_server.core.tokens import hash_token, new_token
from research_bridge_server.database.locks import lock_accounts
from research_bridge_server.invitations.models import CreatedInvitation, InvitationRecord
from research_bridge_server.invitations.repository import InvitationRepository
from research_bridge_server.people.events import AccessReduced
from research_bridge_server.people.models import Role
from research_bridge_server.people.service import require_owner

logger = logging.getLogger(__name__)

INVITATION_LIFETIME = timedelta(days=7)


def cancel_links_of(connection: Connection, event: AccessReduced) -> None:
    """Listener: a link that somebody kept must not let them, or a friend, in later."""
    InvitationRepository(connection).cancel_all_by(event.person_id, event.at)


class InvitationService:
    """Invitations inside one organization."""

    def __init__(self, connection: Connection, now: datetime) -> None:
        self._invitations = InvitationRepository(connection)
        self._authentication = AuthenticationService(connection, now)
        self._connection = connection
        self._now = now

    def list_open(self, actor: Person) -> Sequence[InvitationRecord]:
        """List open invitations for the actor's organization."""
        require_owner(actor)
        return self._invitations.list_open(actor.organization_id, self._now)

    def create(self, actor: Person, *, name: str, role: Role) -> CreatedInvitation:
        """Create a one-time 7-day invitation storing only the hash of its token."""
        require_owner(actor)
        token = new_token()
        record = self._invitations.add(
            InvitationRecord(
                id="",
                organization_id=actor.organization_id,
                name=name.strip(),
                role=role.value,
                created_by=actor.id,
                created_at=self._now,
                expires_at=self._now + INVITATION_LIFETIME,
                used_at=None,
                cancelled_at=None,
            ),
            hash_token(token),
        )
        logger.info(
            "invitation created",
            extra={"invitation_id": record.id, "role": record.role, "by": actor.id},
        )
        return CreatedInvitation(invitation=record, token=token)

    def cancel(self, actor: Person, invitation_id: str) -> None:
        """Cancel an invitation so its link can no longer be used."""
        lock_accounts(self._connection)
        require_owner(actor)
        record = self._invitations.find(actor.organization_id, invitation_id)
        if record is None:
            raise NotFoundError("There is no invitation with that ID.")
        if record.used_at is not None:
            raise ConflictError("That invitation has already been used.")
        if record.cancelled_at is not None:
            raise ConflictError("That invitation has already been cancelled.")
        self._invitations.mark_cancelled(actor.organization_id, invitation_id, self._now)
        logger.info("invitation cancelled", extra={"invitation_id": invitation_id, "by": actor.id})

    def open(self, token: str) -> InvitationRecord:
        """Look up a usable invitation by its raw token."""
        record = self._invitations.find_by_token_hash(hash_token(token))
        if record is None:
            raise NotFoundError("That invitation link is not valid.")
        if record.used_at is not None:
            raise ConflictError("That invitation link has already been used.")
        if record.cancelled_at is not None:
            raise ConflictError("That invitation link was cancelled.")
        if self._now >= record.expires_at:
            raise ConflictError("That invitation link has expired.")
        return record

    def accept(self, token: str, *, email: str, password: str) -> SignInResult:
        """Create an account from a valid invitation and sign in."""
        lock_accounts(self._connection)
        invitation = self.open(token)
        result = self._authentication.open_account(
            NewAccount(
                invitation.organization_id, invitation.name, email, password, invitation.role
            )
        )
        self._invitations.mark_used(invitation.id, self._now)
        logger.info(
            "invitation used",
            extra={"invitation_id": invitation.id, "person_id": result.person.id},
        )
        return result

"""People management, roles and one-time 7-day invitation links."""

from collections.abc import Sequence
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from enum import StrEnum

from sqlalchemy import Connection

from research_bridge_server.accounts.auth import SESSION_MAX_AGE
from research_bridge_server.accounts.passwords import (
    check_password_length,
    hash_password,
    hash_token,
    new_token,
)
from research_bridge_server.accounts.repository import (
    AccountRecord,
    AccountsRepository,
    InvitationRecord,
)
from research_bridge_server.accounts.service import SignInResult, normalize_email
from research_bridge_server.agents.service import revoke_connections_made_by
from research_bridge_server.core.exceptions import Forbidden, NotFound, RefusedByRule
from research_bridge_server.core.identity import Person

INVITATION_LIFETIME = timedelta(days=7)


class Role(StrEnum):
    """The two roles on a server-mode workspace."""

    OWNER = "owner"
    MEMBER = "member"


@dataclass(frozen=True, slots=True)
class CreatedInvitation:
    """A newly created invitation and its raw one-time token."""

    invitation: InvitationRecord
    token: str


def _require_owner(actor: Person) -> None:
    if actor.role != Role.OWNER:
        raise Forbidden("Only an owner can manage people and invitations.")


class PeopleService:
    """Business logic for people, roles and invitations inside one organization."""

    def __init__(self, connection: Connection, now: datetime) -> None:
        self._store = AccountsRepository(connection)
        self._connection = connection
        self._now = now

    def list_people(self, actor: Person) -> Sequence[AccountRecord]:
        """List active people in the actor's organization."""
        return self._store.list_people(actor.organization_id)

    def change_role(self, actor: Person, person_id: str, role: Role) -> AccountRecord:
        """Change a person's role. Refuses to demote the last active owner."""
        self._store.lock_accounts()
        _require_owner(actor)
        target = self._store.find_person_in_organization(actor.organization_id, person_id)
        if target is None:
            raise NotFound("There is no person with that ID.")
        if (
            target.role == Role.OWNER
            and role != Role.OWNER
            and self._store.count_active_owners(actor.organization_id) <= 1
        ):
            raise RefusedByRule("The last owner cannot become a member.")
        self._store.update_person_role(actor.organization_id, person_id, role.value)
        if role != Role.OWNER:
            self._store.cancel_invitations_by(person_id, self._now)
        updated = self._store.find_person_in_organization(actor.organization_id, person_id)
        assert updated is not None  # noqa: S101
        return updated

    def remove_person(self, actor: Person, person_id: str) -> None:
        """Soft-remove a person and end all of their sessions immediately."""
        self._store.lock_accounts()
        _require_owner(actor)
        target = self._store.find_person_in_organization(actor.organization_id, person_id)
        if target is None:
            raise NotFound("There is no person with that ID.")
        if (
            target.role == Role.OWNER
            and self._store.count_active_owners(actor.organization_id) <= 1
        ):
            raise RefusedByRule("The last owner cannot be removed.")
        self._store.mark_person_removed(actor.organization_id, person_id, self._now)
        self._store.delete_all_sessions(person_id)
        # Their agent tokens end with their access.
        revoke_connections_made_by(self._connection, actor.organization_id, person_id, self._now)
        # A link they kept must not let them back in.
        self._store.cancel_invitations_by(person_id, self._now)

    def list_invitations(self, actor: Person) -> Sequence[InvitationRecord]:
        """List open invitations for the actor's organization."""
        _require_owner(actor)
        return self._store.list_invitations(actor.organization_id, self._now)

    def create_invitation(self, actor: Person, *, name: str, role: Role) -> CreatedInvitation:
        """Create a one-time 7-day invitation storing only the hash of its token."""
        _require_owner(actor)
        token = new_token()
        record = self._store.create_invitation(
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
        return CreatedInvitation(invitation=record, token=token)

    def cancel_invitation(self, actor: Person, invitation_id: str) -> None:
        """Cancel an invitation so its link can no longer be used."""
        self._store.lock_accounts()
        _require_owner(actor)
        record = self._store.find_invitation_by_id(actor.organization_id, invitation_id)
        if record is None:
            raise NotFound("There is no invitation with that ID.")
        if record.used_at is not None:
            raise RefusedByRule("That invitation has already been used.")
        if record.cancelled_at is not None:
            raise RefusedByRule("That invitation has already been cancelled.")
        self._store.mark_invitation_cancelled(actor.organization_id, invitation_id, self._now)

    def open_invitation(self, token: str) -> InvitationRecord:
        """Look up a usable invitation by its raw token."""
        record = self._store.find_invitation_by_token_hash(hash_token(token))
        if record is None:
            raise NotFound("That invitation link is not valid.")
        if record.used_at is not None:
            raise RefusedByRule("That invitation link has already been used.")
        if record.cancelled_at is not None:
            raise RefusedByRule("That invitation link was cancelled.")
        if self._now >= record.expires_at:
            raise RefusedByRule("That invitation link has expired.")
        return record

    def _bring_back(
        self, removed: AccountRecord, invitation: InvitationRecord, password: str
    ) -> AccountRecord:
        """Use the same record again, so the history of their work stays theirs."""
        self._store.restore_person(
            removed.id,
            name=invitation.name,
            password_hash=hash_password(password),
            role=invitation.role,
            now=self._now,
        )
        # A reset link from before the removal must not open the account again.
        self._store.end_password_resets(removed.id, self._now)
        return replace(removed, name=invitation.name, role=invitation.role, removed_at=None)

    def accept_invitation(self, token: str, *, email: str, password: str) -> SignInResult:
        """Create an account from a valid invitation and issue a session."""
        self._store.lock_accounts()
        invitation = self.open_invitation(token)
        normalized_email = normalize_email(email)
        removed = self._store.find_removed_person(invitation.organization_id, normalized_email)
        if removed is None and self._store.email_exists(normalized_email):
            raise RefusedByRule("An account already uses that email address.")
        check_password_length(password)
        if removed is None:
            account = self._store.create_person(
                organization_id=invitation.organization_id,
                name=invitation.name,
                email=normalized_email,
                password_hash=hash_password(password),
                role=invitation.role,
                now=self._now,
            )
        else:
            account = self._bring_back(removed, invitation, password)
        self._store.mark_invitation_used(invitation.id, self._now)
        session_token = new_token()
        self._store.create_session(
            person_id=account.id,
            token_hash=hash_token(session_token),
            now=self._now,
            expires_at=self._now + SESSION_MAX_AGE,
        )
        return SignInResult(
            person=Person(
                id=account.id,
                organization_id=account.organization_id,
                name=account.name,
                role=account.role,
            ),
            session_token=session_token,
        )

"""What an owner can do with people. Other areas ask it for names."""

import logging
from collections.abc import Collection, Sequence
from dataclasses import replace
from datetime import datetime

from sqlalchemy import Connection

from research_bridge_server.core.exceptions import (
    ConflictError,
    NotFoundError,
    PermissionDeniedError,
)
from research_bridge_server.core.identity import Person
from research_bridge_server.database.locks import lock_accounts
from research_bridge_server.people.events import AccessListener, AccessReduced
from research_bridge_server.people.models import Member, Role
from research_bridge_server.people.repository import PeopleRepository

logger = logging.getLogger(__name__)


def require_owner(actor: Person) -> None:
    """Raise PermissionDeniedError unless this person is an owner."""
    if actor.role != Role.OWNER:
        raise PermissionDeniedError("Only an owner can manage people and invitations.")


class PeopleService:
    """People and roles inside one organization."""

    def __init__(
        self, connection: Connection, now: datetime, listeners: Sequence[AccessListener]
    ) -> None:
        self._people = PeopleRepository(connection)
        self._connection = connection
        self._listeners = listeners
        self._now = now

    def list_people(self, actor: Person) -> Sequence[Member]:
        """List active people in the actor's organization."""
        return self._people.list_people(actor.organization_id)

    def names_of(self, actor: Person, person_ids: Collection[str]) -> dict[str, str]:
        """Return names by ID, also of removed people, so that history keeps its names."""
        return self._people.names_by_ids(actor.organization_id, person_ids)

    def change_role(self, actor: Person, person_id: str, role: Role) -> Member:
        """Change a person's role. Refuses to demote the last active owner."""
        target = self._lock_member(actor, person_id)
        if role != Role.OWNER:
            self._keep_an_owner(target, "The last owner cannot become a member.")
        self._people.save_role(actor.organization_id, person_id, role)
        if role != Role.OWNER:
            self._announce(target, is_removed=False)
        logger.info(
            "role changed", extra={"person_id": person_id, "role": role.value, "by": actor.id}
        )
        return replace(target, role=role)

    def remove_person(self, actor: Person, person_id: str) -> None:
        """Remove a person. Their sessions, links and agent tokens end in the same transaction."""
        target = self._lock_member(actor, person_id)
        self._keep_an_owner(target, "The last owner cannot be removed.")
        self._people.mark_removed(actor.organization_id, person_id, self._now)
        self._announce(target, is_removed=True)
        logger.info("person removed", extra={"person_id": person_id, "by": actor.id})

    def _lock_member(self, actor: Person, person_id: str) -> Member:
        lock_accounts(self._connection)
        require_owner(actor)
        target = self._people.find(actor.organization_id, person_id)
        if target is None:
            raise NotFoundError("There is no person with that ID.")
        return target

    def _keep_an_owner(self, target: Member, refusal: str) -> None:
        if target.role != Role.OWNER:
            return
        if self._people.count_active_owners(target.organization_id) <= 1:
            raise ConflictError(refusal)

    def _announce(self, member: Member, *, is_removed: bool) -> None:
        event = AccessReduced(member.organization_id, member.id, is_removed, self._now)
        for listener in self._listeners:
            listener(self._connection, event)

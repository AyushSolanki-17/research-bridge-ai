"""What a person can do with script keys."""

import logging
from collections.abc import Sequence
from datetime import date, datetime, timedelta
from uuid import uuid4

from sqlalchemy import Connection

from research_bridge_server.core.identity import Person
from research_bridge_server.projects.service import ProjectService
from research_bridge_server.script_keys.exceptions import ScriptKeyInvalid, ScriptKeyNotFound
from research_bridge_server.script_keys.models import (
    DEFAULT_KEY_DAYS,
    LAST_FOUR_LENGTH,
    MAX_KEY_NAME_LENGTH,
    CreatedScriptKey,
    ScriptKey,
    generate_secret,
    hash_key,
)
from research_bridge_server.script_keys.repository import (
    ScriptKeyRepository,
    find_key_by_hash,
    touch_key_usage,
)

logger = logging.getLogger(__name__)


class ScriptKeyService:
    """Script keys of the person's organization, inside one transaction."""

    def __init__(
        self,
        connection: Connection,
        person: Person,
        now: datetime,
        projects: ProjectService,
    ) -> None:
        self._store = ScriptKeyRepository(connection, person.organization_id)
        self._person = person
        self._now = now
        self._projects = projects

    def list_all(self, project_id: str) -> Sequence[ScriptKey]:
        """Return active script keys for a project."""
        self._projects.find(project_id)
        return self._store.list_for_project(project_id)

    def create(
        self,
        project_id: str,
        *,
        name: str,
        ends_on: date | None = None,
    ) -> CreatedScriptKey:
        """Create a new script key for one project and return its secret once."""
        self._projects.lock(project_id)
        clean_name = name.strip()
        if not clean_name:
            raise ScriptKeyInvalid("A script key needs a name.")
        if len(clean_name) > MAX_KEY_NAME_LENGTH:
            raise ScriptKeyInvalid(
                f"A script key name may be at most {MAX_KEY_NAME_LENGTH} characters."
            )
        today = self._now.date()
        expiry = ends_on if ends_on is not None else today + timedelta(days=DEFAULT_KEY_DAYS)
        if expiry < today:
            raise ScriptKeyInvalid("The end date must be today or later.")
        secret = generate_secret()
        key = ScriptKey(
            id=str(uuid4()),
            organization_id=self._person.organization_id,
            project_id=project_id,
            name=clean_name,
            last_four=secret[-LAST_FOUR_LENGTH:],
            made_by=self._person.id,
            made_at=self._now,
            ends_on=expiry,
            last_used_at=None,
            last_used_from=None,
        )
        self._store.add(key, hash_key(secret))
        logger.info("script key created", extra={"key_id": key.id, "project_id": project_id})
        return CreatedScriptKey(key=key, secret=secret)

    def cancel(self, key_id: str) -> None:
        """Cancel a script key so it stops working immediately."""
        existing = self._store.find(key_id)
        if existing is None:
            raise ScriptKeyNotFound(
                "There is no such script key. It may be in another organization."
            )
        self._store.cancel(key_id, self._now)
        logger.info("script key cancelled", extra={"key_id": key_id})


def verify_script_key(
    connection: Connection,
    secret: str,
    *,
    now: datetime,
    from_ip: str | None,
) -> ScriptKey | None:
    """Validate a Bearer script key and record its usage. Never logs the secret."""
    key = find_key_by_hash(connection, hash_key(secret))
    if key is None or not key.is_active(now.date()):
        return None
    touch_key_usage(connection, key.id, used_at=now, used_from=from_ip)
    return key

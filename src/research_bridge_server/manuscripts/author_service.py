"""What a person can do with the authors of a manuscript."""

import logging
from uuid import uuid4

from sqlalchemy import Connection

from research_bridge_server.core.identity import Person
from research_bridge_server.manuscripts.author_repository import AuthorRepository
from research_bridge_server.manuscripts.exceptions import AuthorNotFound
from research_bridge_server.manuscripts.models import Manuscript
from research_bridge_server.manuscripts.schemas import CreateAuthorRequest, UpdateAuthorRequest
from research_bridge_server.manuscripts.service import ManuscriptService

logger = logging.getLogger(__name__)


class AuthorService:
    """Authors of the person's organization. Every change answers with the whole manuscript."""

    def __init__(
        self,
        connection: Connection,
        person: Person,
        manuscripts: ManuscriptService,
    ) -> None:
        self._store = AuthorRepository(connection, person.organization_id)
        self._manuscripts = manuscripts

    def add(self, manuscript_id: str, new: CreateAuthorRequest) -> Manuscript:
        """Add an author to a manuscript. Never logs the author's name."""
        row = self._manuscripts.lock(manuscript_id)
        existing = self._store.of_manuscripts([manuscript_id]).get(manuscript_id, [])
        author_id = str(uuid4())
        self._store.add(
            {
                "id": author_id,
                "project_id": row.project_id,
                "manuscript_id": manuscript_id,
                "name": new["name"],
                "position": new.get("order", len(existing)),
                "role": new.get("role", ""),
            }
        )
        logger.info("manuscript author added", extra={"manuscript_id": manuscript_id})
        return self._manuscripts.record_change(manuscript_id)

    def change(
        self, manuscript_id: str, author_id: str, changes: UpdateAuthorRequest
    ) -> Manuscript:
        """Update an author on a manuscript. Never logs the author's name."""
        self._manuscripts.lock(manuscript_id)
        if self._store.find_row(manuscript_id, author_id) is None:
            raise AuthorNotFound("There is no such author in this manuscript.")
        values: dict[str, object] = {}
        if "name" in changes:
            values["name"] = changes["name"]
        if "order" in changes:
            values["position"] = changes["order"]
        if "role" in changes:
            values["role"] = changes["role"]
        if values:
            self._store.save(author_id, values)
        logger.info("manuscript author changed", extra={"manuscript_id": manuscript_id})
        return self._manuscripts.record_change(manuscript_id)

    def delete(self, manuscript_id: str, author_id: str) -> Manuscript:
        """Remove an author from a manuscript."""
        self._manuscripts.lock(manuscript_id)
        if self._store.find_row(manuscript_id, author_id) is None:
            raise AuthorNotFound("There is no such author in this manuscript.")
        self._store.delete(author_id)
        logger.info("manuscript author deleted", extra={"manuscript_id": manuscript_id})
        return self._manuscripts.record_change(manuscript_id)

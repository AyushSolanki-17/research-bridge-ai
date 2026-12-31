"""What a person can do with the sections of a manuscript."""

import logging
from collections.abc import Sequence
from uuid import uuid4

from sqlalchemy import Connection

from research_bridge_server.claims.service import ClaimService
from research_bridge_server.core.identity import Person
from research_bridge_server.manuscripts.exceptions import SectionNotFound
from research_bridge_server.manuscripts.models import Manuscript, SectionState
from research_bridge_server.manuscripts.schemas import CreateSectionRequest, UpdateSectionRequest
from research_bridge_server.manuscripts.section_repository import SectionRepository
from research_bridge_server.manuscripts.service import ManuscriptService
from research_bridge_server.traceability.models import RecordKind
from research_bridge_server.traceability.service import LinkService

logger = logging.getLogger(__name__)


class SectionService:
    """Sections of the person's organization. Every change answers with the whole manuscript."""

    def __init__(
        self,
        connection: Connection,
        person: Person,
        manuscripts: ManuscriptService,
        claims: ClaimService,
        links: LinkService,
    ) -> None:
        self._store = SectionRepository(connection, person.organization_id)
        self._manuscripts = manuscripts
        self._claims = claims
        self._links = links

    def add(self, manuscript_id: str, new: CreateSectionRequest) -> Manuscript:
        """Add a section to a manuscript."""
        row = self._manuscripts.lock(manuscript_id)
        existing = self._store.of_manuscripts([manuscript_id]).get(manuscript_id, [])
        section_id = str(uuid4())
        self._store.add(
            {
                "id": section_id,
                "project_id": row.project_id,
                "manuscript_id": manuscript_id,
                "name": new["name"],
                "position": new.get("order", len(existing)),
                "state": new.get("state", SectionState.NOT_STARTED),
            }
        )
        if "claims" in new:
            self._place_claims(row.project_id, section_id, new["claims"])
        logger.info("manuscript section added", extra={"manuscript_id": manuscript_id})
        return self._manuscripts.record_change(manuscript_id)

    def change(
        self, manuscript_id: str, section_id: str, changes: UpdateSectionRequest
    ) -> Manuscript:
        """Update a section and optionally replace its assigned claims."""
        row = self._manuscripts.lock(manuscript_id)
        if self._store.find_row(manuscript_id, section_id) is None:
            raise SectionNotFound("There is no such section in this manuscript.")
        values: dict[str, object] = {}
        if "name" in changes:
            values["name"] = changes["name"]
        if "order" in changes:
            values["position"] = changes["order"]
        if "state" in changes:
            values["state"] = changes["state"]
        if values:
            self._store.save(section_id, values)
        if "claims" in changes:
            self._place_claims(row.project_id, section_id, changes["claims"])
        logger.info("manuscript section changed", extra={"manuscript_id": manuscript_id})
        return self._manuscripts.record_change(manuscript_id)

    def delete(self, manuscript_id: str, section_id: str) -> Manuscript:
        """Remove a section from a manuscript."""
        self._manuscripts.lock(manuscript_id)
        if self._store.find_row(manuscript_id, section_id) is None:
            raise SectionNotFound("There is no such section in this manuscript.")
        self._links.require_no_links(RecordKind.SECTION, section_id, "section")
        self._store.delete(section_id)
        logger.info("manuscript section deleted", extra={"manuscript_id": manuscript_id})
        return self._manuscripts.record_change(manuscript_id)

    def _place_claims(self, project_id: str, section_id: str, claim_ids: Sequence[str]) -> None:
        self._claims.require_in_project(project_id, claim_ids)
        self._store.place_claims(project_id, section_id, claim_ids)

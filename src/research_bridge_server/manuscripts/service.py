"""What a person can do with manuscripts, sections and authors."""

import logging
from collections.abc import Sequence
from datetime import date, datetime
from typing import Any
from uuid import uuid4

from sqlalchemy import Connection, Row

from research_bridge_server.claims.exceptions import ClaimNotFound
from research_bridge_server.claims.models import Claim, ClaimFlag
from research_bridge_server.claims.service import ClaimService
from research_bridge_server.core.identity import Person
from research_bridge_server.manuscripts.exceptions import (
    AuthorNotFound,
    ManuscriptChanged,
    ManuscriptNotFound,
    SectionNotFound,
)
from research_bridge_server.manuscripts.models import (
    CheckCount,
    Manuscript,
    ManuscriptAuthor,
    ManuscriptSection,
    ManuscriptState,
    SectionState,
)
from research_bridge_server.manuscripts.repository import ManuscriptRepository
from research_bridge_server.manuscripts.schemas import (
    AuthorChanges,
    ManuscriptChanges,
    NewAuthor,
    NewManuscript,
    NewSection,
    SectionChanges,
)
from research_bridge_server.projects.models import Part, Project
from research_bridge_server.projects.service import ProjectService
from research_bridge_server.traceability.exceptions import RecordHasLinks
from research_bridge_server.traceability.models import RecordKind
from research_bridge_server.traceability.repository import has_links

logger = logging.getLogger(__name__)


class ManuscriptService:
    """Paper plans of the person's organization, inside one transaction."""

    def __init__(
        self,
        connection: Connection,
        person: Person,
        now: datetime,
        projects: ProjectService,
        claims: ClaimService,
    ) -> None:
        self._store = ManuscriptRepository(connection, person.organization_id)
        self._connection = connection
        self._organization_id = person.organization_id
        self._person = person
        self._now = now
        self._projects = projects
        self._claims = claims

    def list_all(self, project_id: str) -> Sequence[Manuscript]:
        """Return every manuscript in a project, newest first."""
        project = self._projects.find(project_id)
        rows = self._store.list_rows(project_id)
        if not rows:
            return []
        ids = [row.id for row in rows]
        sections_map = self._store.sections_for(ids)
        authors_map = self._store.authors_for(ids)
        project_claims = self._claims.list_all(project_id)
        milestones = {m.id: m.due_on for m in project.milestones}
        return [
            self._build(
                row,
                sections_map.get(row.id, []),
                authors_map.get(row.id, []),
                milestones.get(row.milestone_id) if row.milestone_id else None,
                project_claims,
            )
            for row in rows
        ]

    def find(self, manuscript_id: str) -> Manuscript:
        """Return one manuscript with sections, authors, deadline and checks."""
        row = self._store.find_row(manuscript_id)
        if row is None:
            raise ManuscriptNotFound(
                "There is no such manuscript. It may be in another organization."
            )
        project = self._projects.find(row.project_id)
        sections = self._store.sections_for([row.id]).get(row.id, [])
        authors = self._store.authors_for([row.id]).get(row.id, [])
        project_claims = self._claims.list_all(row.project_id)
        deadline = _milestone_due_on(project, row.milestone_id)
        return self._build(row, sections, authors, deadline, project_claims)

    def create(self, project_id: str, new: NewManuscript) -> Manuscript:
        """Create a manuscript and optionally attach a project milestone deadline."""
        self._require_research(project_id)
        milestone_id: str | None = None
        deadline = new.get("deadline")
        if deadline is not None:
            milestone_id = self._create_deadline_milestone(project_id, new["title"], deadline)
        manuscript_id = str(uuid4())
        self._store.add_manuscript(
            {
                "id": manuscript_id,
                "project_id": project_id,
                "title": new["title"],
                "venue": new.get("venue", ""),
                "state": ManuscriptState.WRITING,
                "milestone_id": milestone_id,
                "version": 1,
                "created_at": self._now,
                "created_by": self._person.id,
            }
        )
        logger.info("manuscript created", extra={"manuscript_id": manuscript_id})
        return self.find(manuscript_id)

    def change(self, manuscript_id: str, changes: ManuscriptChanges) -> Manuscript:
        """Update a manuscript if its version matches."""
        if "version" not in changes:
            raise ManuscriptChanged(
                "Include the current version to change this manuscript. Reload the page."
            )
        row = self._store.find_row(manuscript_id, lock=True)
        if row is None:
            raise ManuscriptNotFound(
                "There is no such manuscript. It may be in another organization."
            )
        self._require_research(row.project_id)
        if row.version != changes["version"]:
            raise ManuscriptChanged(
                "This manuscript changed since you opened it. Reload the page and try again."
            )
        title = changes.get("title", row.title)
        milestone_id = row.milestone_id
        if "deadline" in changes:
            milestone_id = self._sync_deadline_milestone(
                row.project_id, milestone_id, title, changes["deadline"]
            )
        state = changes.get("state", ManuscriptState(row.state))
        if milestone_id is not None and ("state" in changes or "deadline" in changes):
            # A paper that left writing has no deadline to meet any more.
            done = state is not ManuscriptState.WRITING
            self._projects.change_milestone(row.project_id, milestone_id, {"done": done})
        saved = self._store.save_manuscript(
            manuscript_id,
            {
                "title": title,
                "venue": changes.get("venue", row.venue),
                "state": state,
                "milestone_id": milestone_id,
            },
            expected_version=row.version,
        )
        if not saved:
            raise ManuscriptChanged(
                "This manuscript changed since you opened it. Reload the page and try again."
            )
        logger.info("manuscript changed", extra={"manuscript_id": manuscript_id})
        return self.find(manuscript_id)

    def add_section(self, manuscript_id: str, new: NewSection) -> Manuscript:
        """Add a section to a manuscript."""
        row = self._lock_manuscript(manuscript_id)
        existing = self._store.sections_for([manuscript_id]).get(manuscript_id, [])
        section_id = str(uuid4())
        self._store.add_section(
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
        self._store.bump_version(manuscript_id)
        logger.info("manuscript section added", extra={"manuscript_id": manuscript_id})
        return self.find(manuscript_id)

    def change_section(
        self, manuscript_id: str, section_id: str, changes: SectionChanges
    ) -> Manuscript:
        """Update a section and optionally replace its assigned claims."""
        row = self._lock_manuscript(manuscript_id)
        if self._store.find_section_row(manuscript_id, section_id) is None:
            raise SectionNotFound("There is no such section in this manuscript.")
        values: dict[str, object] = {}
        if "name" in changes:
            values["name"] = changes["name"]
        if "order" in changes:
            values["position"] = changes["order"]
        if "state" in changes:
            values["state"] = changes["state"]
        if values:
            self._store.save_section(section_id, values)
        if "claims" in changes:
            self._place_claims(row.project_id, section_id, changes["claims"])
        self._store.bump_version(manuscript_id)
        logger.info("manuscript section changed", extra={"manuscript_id": manuscript_id})
        return self.find(manuscript_id)

    def delete_section(self, manuscript_id: str, section_id: str) -> Manuscript:
        """Remove a section from a manuscript."""
        self._lock_manuscript(manuscript_id)
        if self._store.find_section_row(manuscript_id, section_id) is None:
            raise SectionNotFound("There is no such section in this manuscript.")
        if has_links(self._connection, self._organization_id, RecordKind.SECTION, section_id):
            raise RecordHasLinks(
                "This section is linked to other records. Remove its links before deleting it."
            )
        self._store.delete_section(section_id)
        self._store.bump_version(manuscript_id)
        logger.info("manuscript section deleted", extra={"manuscript_id": manuscript_id})
        return self.find(manuscript_id)

    def add_author(self, manuscript_id: str, new: NewAuthor) -> Manuscript:
        """Add an author to a manuscript. Never logs the author's name."""
        row = self._lock_manuscript(manuscript_id)
        existing = self._store.authors_for([manuscript_id]).get(manuscript_id, [])
        author_id = str(uuid4())
        self._store.add_author(
            {
                "id": author_id,
                "project_id": row.project_id,
                "manuscript_id": manuscript_id,
                "name": new["name"],
                "position": new.get("order", len(existing)),
                "role": new.get("role", ""),
            }
        )
        self._store.bump_version(manuscript_id)
        logger.info("manuscript author added", extra={"manuscript_id": manuscript_id})
        return self.find(manuscript_id)

    def change_author(
        self, manuscript_id: str, author_id: str, changes: AuthorChanges
    ) -> Manuscript:
        """Update an author on a manuscript. Never logs the author's name."""
        self._lock_manuscript(manuscript_id)
        if self._store.find_author_row(manuscript_id, author_id) is None:
            raise AuthorNotFound("There is no such author in this manuscript.")
        values: dict[str, object] = {}
        if "name" in changes:
            values["name"] = changes["name"]
        if "order" in changes:
            values["position"] = changes["order"]
        if "role" in changes:
            values["role"] = changes["role"]
        if values:
            self._store.save_author(author_id, values)
        self._store.bump_version(manuscript_id)
        logger.info("manuscript author changed", extra={"manuscript_id": manuscript_id})
        return self.find(manuscript_id)

    def delete_author(self, manuscript_id: str, author_id: str) -> Manuscript:
        """Remove an author from a manuscript."""
        self._lock_manuscript(manuscript_id)
        if self._store.find_author_row(manuscript_id, author_id) is None:
            raise AuthorNotFound("There is no such author in this manuscript.")
        self._store.delete_author(author_id)
        self._store.bump_version(manuscript_id)
        logger.info("manuscript author deleted", extra={"manuscript_id": manuscript_id})
        return self.find(manuscript_id)

    def _lock_manuscript(self, manuscript_id: str) -> Row[tuple[Any, ...]]:
        row = self._store.find_row(manuscript_id, lock=True)
        if row is None:
            raise ManuscriptNotFound(
                "There is no such manuscript. It may be in another organization."
            )
        self._require_research(row.project_id)
        return row

    def _place_claims(self, project_id: str, section_id: str, claim_ids: Sequence[str]) -> None:
        known = {claim.id for claim in self._claims.list_all(project_id)}
        if not known.issuperset(claim_ids):
            raise ClaimNotFound("There is no such claim in this project.")
        self._store.replace_section_claims(project_id, section_id, claim_ids)

    def _require_research(self, project_id: str) -> None:
        self._projects.lock(project_id).require_part(Part.RESEARCH)

    def _create_deadline_milestone(self, project_id: str, title: str, deadline: date) -> str:
        name = f"{title} deadline"
        before = {milestone.id for milestone in self._projects.find(project_id).milestones}
        project = self._projects.add_milestone(project_id, {"name": name, "due_on": deadline})
        return next(milestone.id for milestone in project.milestones if milestone.id not in before)

    def _sync_deadline_milestone(
        self,
        project_id: str,
        milestone_id: str | None,
        title: str,
        deadline: date | None,
    ) -> str | None:
        if deadline is None:
            if milestone_id is not None:
                self._projects.delete_milestone(project_id, milestone_id)
            return None
        if milestone_id is None:
            return self._create_deadline_milestone(project_id, title, deadline)
        self._projects.change_milestone(project_id, milestone_id, {"due_on": deadline})
        return milestone_id

    def _build(
        self,
        row: Row[tuple[Any, ...]],
        sections: Sequence[ManuscriptSection],
        authors: Sequence[ManuscriptAuthor],
        deadline: date | None,
        project_claims: Sequence[Claim],
    ) -> Manuscript:
        placed_claims = {claim_id for section in sections for claim_id in section.claims}
        to_check = (
            CheckCount(
                reason="flagged_claims",
                count=sum(1 for claim in project_claims if claim.flags),
            ),
            CheckCount(
                reason="claims_without_proof",
                count=sum(1 for claim in project_claims if ClaimFlag.NO_PROOF in claim.flags),
            ),
            CheckCount(
                reason="claims_in_no_section",
                count=sum(1 for claim in project_claims if claim.id not in placed_claims),
            ),
            CheckCount(
                reason="claims_on_one_run",
                count=sum(1 for claim in project_claims if ClaimFlag.ONLY_ONE_RUN in claim.flags),
            ),
        )
        return Manuscript(
            id=row.id,
            project_id=row.project_id,
            title=row.title,
            venue=row.venue,
            state=ManuscriptState(row.state),
            sections=tuple(sections),
            authors=tuple(authors),
            deadline=deadline,
            to_check=to_check,
            version=row.version,
        )


def _milestone_due_on(project: Project, milestone_id: str | None) -> date | None:
    if milestone_id is None:
        return None
    for milestone in project.milestones:
        if milestone.id == milestone_id:
            return milestone.due_on
    return None

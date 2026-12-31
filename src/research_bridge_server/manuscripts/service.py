"""What a person can do with manuscripts."""

import logging
from collections.abc import Sequence
from datetime import datetime
from typing import Any
from uuid import uuid4

from sqlalchemy import Connection, Row

from research_bridge_server.claims.service import ClaimService
from research_bridge_server.core.identity import Person
from research_bridge_server.manuscripts.author_repository import AuthorRepository
from research_bridge_server.manuscripts.deadlines import ManuscriptDeadlines
from research_bridge_server.manuscripts.exceptions import ManuscriptChanged, ManuscriptNotFound
from research_bridge_server.manuscripts.models import Manuscript, ManuscriptState, count_checks
from research_bridge_server.manuscripts.repository import ManuscriptRepository
from research_bridge_server.manuscripts.schemas import (
    CreateManuscriptRequest,
    UpdateManuscriptRequest,
)
from research_bridge_server.manuscripts.section_repository import SectionRepository
from research_bridge_server.projects.models import Part, Project
from research_bridge_server.projects.service import ProjectService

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
        deadlines: ManuscriptDeadlines,
    ) -> None:
        self._store = ManuscriptRepository(connection, person.organization_id)
        self._sections = SectionRepository(connection, person.organization_id)
        self._authors = AuthorRepository(connection, person.organization_id)
        self._person = person
        self._now = now
        self._projects = projects
        self._claims = claims
        self._deadlines = deadlines

    def list_all(self, project_id: str) -> Sequence[Manuscript]:
        """Return every manuscript in a project, newest first."""
        project = self._projects.find(project_id)
        return self._build(project, self._store.list_rows(project_id))

    def find(self, manuscript_id: str) -> Manuscript:
        """Return one manuscript with sections, authors, deadline and checks."""
        row = self._store.find_row(manuscript_id)
        if row is None:
            raise _not_found()
        return self._build(self._projects.find(row.project_id), [row])[0]

    def create(self, project_id: str, new: CreateManuscriptRequest) -> Manuscript:
        """Create a manuscript and optionally attach a project milestone deadline."""
        self._require_research(project_id)
        milestone_id: str | None = None
        deadline = new.get("deadline")
        if deadline is not None:
            milestone_id = self._deadlines.add(project_id, new["title"], deadline)
        manuscript_id = str(uuid4())
        self._store.add(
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

    def change(self, manuscript_id: str, changes: UpdateManuscriptRequest) -> Manuscript:
        """Update a manuscript if its version matches."""
        if "version" not in changes:
            raise ManuscriptChanged(
                "Include the current version to change this manuscript. Reload the page."
            )
        row = self.lock(manuscript_id)
        if row.version != changes["version"]:
            raise ManuscriptChanged(
                "This manuscript changed since you opened it. Reload the page and try again."
            )
        title = changes.get("title", row.title)
        state = changes.get("state", ManuscriptState(row.state))
        milestone_id = row.milestone_id
        if "deadline" in changes:
            milestone_id = self._deadlines.move(
                row.project_id, milestone_id, title, changes["deadline"]
            )
        if milestone_id is not None and ("state" in changes or "deadline" in changes):
            # A paper that left writing has no deadline to meet any more.
            self._deadlines.finish(
                row.project_id, milestone_id, done=state is not ManuscriptState.WRITING
            )
        saved = self._store.save(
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

    def lock(self, manuscript_id: str) -> Row[tuple[Any, ...]]:
        """Return a manuscript that nobody else can change until this transaction ends."""
        row = self._store.find_row(manuscript_id, lock=True)
        if row is None:
            raise _not_found()
        self._require_research(row.project_id)
        return row

    def record_change(self, manuscript_id: str) -> Manuscript:
        """Give the manuscript a new version after one of its parts changed, and return it."""
        self._store.bump_version(manuscript_id)
        return self.find(manuscript_id)

    def _build(self, project: Project, rows: Sequence[Row[tuple[Any, ...]]]) -> list[Manuscript]:
        if not rows:
            return []
        ids = [row.id for row in rows]
        sections = self._sections.of_manuscripts(ids)
        authors = self._authors.of_manuscripts(ids)
        claims = self._claims.list_all(project.id)
        due_dates = {milestone.id: milestone.due_on for milestone in project.milestones}
        return [
            Manuscript(
                id=row.id,
                project_id=row.project_id,
                title=row.title,
                venue=row.venue,
                state=ManuscriptState(row.state),
                sections=tuple(sections.get(row.id, ())),
                authors=tuple(authors.get(row.id, ())),
                deadline=due_dates.get(row.milestone_id),
                to_check=count_checks(claims, sections.get(row.id, ())),
                version=row.version,
            )
            for row in rows
        ]

    def _require_research(self, project_id: str) -> None:
        self._projects.lock(project_id).require_part(Part.RESEARCH)


def _not_found() -> ManuscriptNotFound:
    return ManuscriptNotFound("There is no such manuscript. It may be in another organization.")

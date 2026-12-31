"""What a person can do with the papers of a project."""

import asyncio
import logging
from collections.abc import Sequence
from dataclasses import replace
from datetime import datetime
from uuid import uuid4

from sqlalchemy import Connection

from research_bridge_server.core.identity import Person
from research_bridge_server.paper_search.openalex_client import DOI, OpenAlex, Paper
from research_bridge_server.project_papers.events import DeleteGuard
from research_bridge_server.project_papers.exceptions import (
    InvalidDoi,
    PaperAlreadyAdded,
    PaperChanged,
    PaperHasNotes,
    PaperNotFound,
)
from research_bridge_server.project_papers.models import ProjectPaper
from research_bridge_server.project_papers.repository import PaperRepository
from research_bridge_server.project_papers.schemas import (
    CreateProjectPaperRequest,
    UpdateProjectPaperRequest,
)
from research_bridge_server.projects.models import Part
from research_bridge_server.projects.service import ProjectService
from research_bridge_server.questions.service import QuestionService

logger = logging.getLogger(__name__)


class PaperService:
    """Project papers of the person's organization, inside one transaction."""

    def __init__(
        self,
        connection: Connection,
        person: Person,
        now: datetime,
        projects: ProjectService,
        questions: QuestionService,
        delete_guards: Sequence[DeleteGuard],
    ) -> None:
        self._store = PaperRepository(connection, person.organization_id)
        self._connection = connection
        self._organization_id = person.organization_id
        self._now = now
        self._projects = projects
        self._questions = questions
        self._delete_guards = delete_guards

    def list_all(self, project_id: str) -> Sequence[ProjectPaper]:
        """Return every paper in a project, newest first."""
        self._projects.find(project_id)
        return self._store.list_all(project_id)

    def find(self, paper_id: str) -> ProjectPaper:
        """Return one project paper. Raises PaperNotFound."""
        found = self._store.find(paper_id)
        if found is None:
            raise PaperNotFound("There is no such paper. It may be in another organization.")
        return found

    def lock(self, paper_id: str) -> ProjectPaper:
        """Return a paper that nobody else can change until this transaction ends."""
        found = self._store.find(paper_id, lock=True)
        if found is None:
            raise PaperNotFound("There is no such paper. It may be in another organization.")
        return found

    async def add(
        self,
        project_id: str,
        new: CreateProjectPaperRequest,
        openalex: OpenAlex,
        *,
        suggested_by: str | None = None,
    ) -> ProjectPaper:
        """Look up a paper by DOI in OpenAlex and save it to the project.

        Nothing is locked while OpenAlex answers: another request waiting for that lock would
        stop the server. The project is locked and checked again before saving.
        """
        self._projects.find(project_id).require_part(Part.RESEARCH)
        doi = _normalize_doi(new["doi"])
        question_id = new.get("question_id")
        if question_id is not None:
            self._questions.require_in_project(project_id, question_id)
        if self._store.has_doi(project_id, doi):
            raise PaperAlreadyAdded(f"The paper with DOI {doi} is already in this project.")
        fetched = await openalex.paper(doi)
        paper = self._to_paper(project_id, doi, question_id, fetched, suggested_by)
        await asyncio.to_thread(self._save_new_paper, paper)
        return paper

    def _to_paper(
        self,
        project_id: str,
        doi: str,
        question_id: str | None,
        fetched: Paper,
        suggested_by: str | None,
    ) -> ProjectPaper:
        return ProjectPaper(
            id=str(uuid4()),
            project_id=project_id,
            title=fetched["title"],
            authors=tuple(fetched["authors"]),
            year=fetched["year"],
            venue=fetched["venue"],
            doi=doi,
            licence=fetched.get("licence"),
            source=fetched["source"],
            record_id=fetched["record_id"],
            fetched_at=datetime.fromisoformat(fetched["fetched_at"]),
            question_id=question_id,
            note_count=0,
            added_at=self._now,
            version=1,
            retracted=bool(fetched["retracted"]),
            suggested_by=suggested_by,
        )

    def _save_new_paper(self, paper: ProjectPaper) -> None:
        self._require_research(paper.project_id)
        if paper.question_id is not None:
            self._questions.require_in_project(paper.project_id, paper.question_id)
        if not self._store.add(paper):
            raise PaperAlreadyAdded(f"The paper with DOI {paper.doi} is already in this project.")
        logger.info("project paper added", extra={"project_paper_id": paper.id})

    def change(self, paper_id: str, changes: UpdateProjectPaperRequest) -> ProjectPaper:
        """Link or unlink a paper to a research question if the version matches."""
        if "version" not in changes:
            raise PaperChanged("Include the current version to change this paper. Reload the page.")
        current = self.lock(paper_id)
        self._require_research(current.project_id)
        if current.version != changes["version"]:
            raise PaperChanged(
                "This paper changed since you opened it. Reload the page and try again."
            )
        question_id = changes.get("question_id", current.question_id)
        if question_id is not None:
            self._questions.require_in_project(current.project_id, question_id)
        updated = replace(
            current,
            question_id=question_id,
            version=current.version + 1,
        )
        if not self._store.save(updated, expected_version=current.version):
            raise PaperChanged(
                "This paper changed since you opened it. Reload the page and try again."
            )
        logger.info("project paper changed", extra={"project_paper_id": paper_id})
        return updated

    def delete(self, paper_id: str, *, with_notes: bool = False) -> None:
        """Remove a paper. Refuses with 409 if it has notes unless with_notes is True."""
        current = self.lock(paper_id)
        self._require_research(current.project_id)
        for guard in self._delete_guards:
            guard(self._connection, self._organization_id, paper_id)
        if current.note_count > 0 and not with_notes:
            noun = "note" if current.note_count == 1 else "notes"
            raise PaperHasNotes(
                f"This paper has {current.note_count} {noun}. "
                "Add ?with_notes=true to delete the paper and its notes."
            )
        self._store.delete(paper_id)
        logger.info("project paper deleted", extra={"project_paper_id": paper_id})

    def _require_research(self, project_id: str) -> None:
        self._projects.lock(project_id).require_part(Part.RESEARCH)


def _normalize_doi(raw: str) -> str:
    match = DOI.fullmatch(raw.strip())
    if not match:
        raise InvalidDoi("Enter a valid DOI starting with 10., such as 10.1000/xyz123.")
    return match[1].lower()

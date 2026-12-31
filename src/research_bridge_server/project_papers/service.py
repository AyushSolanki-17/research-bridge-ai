"""What a person can do with papers and notes in a project."""

import asyncio
import logging
from collections.abc import Sequence
from datetime import datetime
from uuid import uuid4

from sqlalchemy import Connection

from research_bridge_server.claims.exceptions import TargetUsedAsProof
from research_bridge_server.claims.models import ProofKind
from research_bridge_server.claims.repository import is_used_as_proof
from research_bridge_server.core.identity import Person
from research_bridge_server.paper_search.openalex_client import DOI, OpenAlex
from research_bridge_server.project_papers.exceptions import (
    InvalidDoi,
    LibraryRecordChanged,
    NoteNotFound,
    PaperAlreadyAdded,
    PaperHasNotes,
    PaperNotFound,
)
from research_bridge_server.project_papers.models import PaperNote, ProjectPaper
from research_bridge_server.project_papers.repository import LibraryRepository
from research_bridge_server.project_papers.schemas import (
    NewNote,
    NewProjectPaper,
    NoteChanges,
    ProjectPaperChanges,
)
from research_bridge_server.projects.models import Part
from research_bridge_server.projects.service import ProjectService
from research_bridge_server.research.exceptions import QuestionNotFound
from research_bridge_server.research.service import ResearchService
from research_bridge_server.traceability.exceptions import RecordHasLinks
from research_bridge_server.traceability.models import RecordKind
from research_bridge_server.traceability.repository import has_links

logger = logging.getLogger(__name__)


class LibraryService:
    """Project papers and notes of the person's organization, inside one transaction."""

    def __init__(
        self,
        connection: Connection,
        person: Person,
        now: datetime,
        projects: ProjectService,
        research: ResearchService,
    ) -> None:
        self._store = LibraryRepository(connection, person.organization_id)
        self._connection = connection
        self._organization_id = person.organization_id
        self._person = person
        self._now = now
        self._projects = projects
        self._research = research

    def list_papers(self, project_id: str) -> Sequence[ProjectPaper]:
        """Return every paper in a project, newest first."""
        self._projects.find(project_id)
        return self._store.list_papers(project_id)

    def find_paper(self, paper_id: str) -> ProjectPaper:
        """Return one project paper. Raises PaperNotFound."""
        found = self._store.find_paper(paper_id)
        if found is None:
            raise PaperNotFound("There is no such paper. It may be in another organization.")
        return found

    async def add_paper(
        self,
        project_id: str,
        new: NewProjectPaper,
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
            self._require_question_in_project(project_id, question_id)
        if self._store.has_doi(project_id, doi):
            raise PaperAlreadyAdded(f"The paper with DOI {doi} is already in this project.")
        fetched = await openalex.paper(doi)
        paper = ProjectPaper(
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
        await asyncio.to_thread(self._save_new_paper, paper)
        return paper

    def _save_new_paper(self, paper: ProjectPaper) -> None:
        self._require_research(paper.project_id)
        if paper.question_id is not None:
            self._require_question_in_project(paper.project_id, paper.question_id)
        if not self._store.add_paper(paper):
            raise PaperAlreadyAdded(f"The paper with DOI {paper.doi} is already in this project.")
        logger.info("project paper added", extra={"project_paper_id": paper.id})

    def change_paper(self, paper_id: str, changes: ProjectPaperChanges) -> ProjectPaper:
        """Link or unlink a paper to a research question if the version matches."""
        if "version" not in changes:
            raise LibraryRecordChanged(
                "Include the current version to change this paper. Reload the page."
            )
        current = self._store.find_paper(paper_id, lock=True)
        if current is None:
            raise PaperNotFound("There is no such paper. It may be in another organization.")
        self._require_research(current.project_id)
        if current.version != changes["version"]:
            raise LibraryRecordChanged(
                "This paper changed since you opened it. Reload the page and try again."
            )
        question_id = changes.get("question_id", current.question_id)
        if question_id is not None:
            self._require_question_in_project(current.project_id, question_id)
        updated = ProjectPaper(
            id=current.id,
            project_id=current.project_id,
            title=current.title,
            authors=current.authors,
            year=current.year,
            venue=current.venue,
            doi=current.doi,
            licence=current.licence,
            source=current.source,
            record_id=current.record_id,
            fetched_at=current.fetched_at,
            question_id=question_id,
            note_count=current.note_count,
            added_at=current.added_at,
            suggested_by=current.suggested_by,
            version=current.version + 1,
            retracted=current.retracted,
        )
        if not self._store.save_paper(updated, expected_version=current.version):
            raise LibraryRecordChanged(
                "This paper changed since you opened it. Reload the page and try again."
            )
        logger.info("project paper changed", extra={"project_paper_id": paper_id})
        return updated

    def delete_paper(self, paper_id: str, *, with_notes: bool = False) -> None:
        """Remove a paper. Refuses with 409 if it has notes unless with_notes is True."""
        current = self._store.find_paper(paper_id, lock=True)
        if current is None:
            raise PaperNotFound("There is no such paper. It may be in another organization.")
        self._require_research(current.project_id)
        if has_links(self._connection, self._organization_id, RecordKind.PAPER, paper_id):
            raise RecordHasLinks(
                "This paper is linked to other records. Remove its links before deleting it."
            )
        if is_used_as_proof(self._connection, self._organization_id, ProofKind.PAPER, paper_id):
            raise TargetUsedAsProof(
                "This paper is used as proof for a claim. Remove the proof before deleting it."
            )
        if current.note_count > 0 and not with_notes:
            noun = "note" if current.note_count == 1 else "notes"
            raise PaperHasNotes(
                f"This paper has {current.note_count} {noun}. "
                "Add ?with_notes=true to delete the paper and its notes."
            )
        self._store.delete_paper(paper_id)
        logger.info("project paper deleted", extra={"project_paper_id": paper_id})

    def list_notes(self, paper_id: str) -> Sequence[PaperNote]:
        """Return every note on a paper, newest first."""
        self.find_paper(paper_id)
        return self._store.list_notes(paper_id)

    def add_note(self, paper_id: str, new: NewNote) -> PaperNote:
        """Add a note to a project paper."""
        paper = self._store.find_paper(paper_id, lock=True)
        if paper is None:
            raise PaperNotFound("There is no such paper. It may be in another organization.")
        self._require_research(paper.project_id)
        note = PaperNote(
            id=str(uuid4()),
            project_id=paper.project_id,
            paper_id=paper.id,
            text=new["text"],
            page=new.get("page"),
            made_by=self._person.id,
            made_at=self._now,
            version=1,
        )
        self._store.add_note(note)
        logger.info("paper note added", extra={"note_id": note.id, "project_paper_id": paper.id})
        return note

    def change_note(self, note_id: str, changes: NoteChanges) -> PaperNote:
        """Change a note if the version matches."""
        if "version" not in changes:
            raise LibraryRecordChanged(
                "Include the current version to change this note. Reload the page."
            )
        current = self._store.find_note(note_id, lock=True)
        if current is None:
            raise NoteNotFound("There is no such note. It may be in another organization.")
        self._require_research(current.project_id)
        if current.version != changes["version"]:
            raise LibraryRecordChanged(
                "This note changed since you opened it. Reload the page and try again."
            )
        updated = PaperNote(
            id=current.id,
            project_id=current.project_id,
            paper_id=current.paper_id,
            text=changes.get("text", current.text),
            page=changes.get("page", current.page),
            made_by=current.made_by,
            made_at=current.made_at,
            version=current.version + 1,
        )
        if not self._store.save_note(updated, expected_version=current.version):
            raise LibraryRecordChanged(
                "This note changed since you opened it. Reload the page and try again."
            )
        logger.info("paper note changed", extra={"note_id": note_id})
        return updated

    def delete_note(self, note_id: str) -> None:
        """Delete a note."""
        current = self._store.find_note(note_id, lock=True)
        if current is None:
            raise NoteNotFound("There is no such note. It may be in another organization.")
        self._require_research(current.project_id)
        self._store.delete_note(note_id)
        logger.info("paper note deleted", extra={"note_id": note_id})

    def _require_research(self, project_id: str) -> None:
        self._projects.lock(project_id).require_part(Part.RESEARCH)

    def _require_question_in_project(self, project_id: str, question_id: str) -> None:
        question = self._research.find_question(question_id)
        if question.project_id != project_id:
            raise QuestionNotFound("There is no such research question in this project.")


def _normalize_doi(raw: str) -> str:
    match = DOI.fullmatch(raw.strip())
    if not match:
        raise InvalidDoi("Enter a valid DOI starting with 10., such as 10.1000/xyz123.")
    return match[1].lower()

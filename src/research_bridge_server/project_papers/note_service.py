"""What a person can do with notes on a paper."""

import logging
from collections.abc import Sequence
from dataclasses import replace
from datetime import datetime
from uuid import uuid4

from sqlalchemy import Connection

from research_bridge_server.core.identity import Person
from research_bridge_server.project_papers.exceptions import NoteChanged, NoteNotFound
from research_bridge_server.project_papers.models import PaperNote
from research_bridge_server.project_papers.note_repository import NoteRepository
from research_bridge_server.project_papers.schemas import CreateNoteRequest, UpdateNoteRequest
from research_bridge_server.project_papers.service import PaperService
from research_bridge_server.projects.models import Part
from research_bridge_server.projects.service import ProjectService

logger = logging.getLogger(__name__)


class NoteService:
    """Notes of the person's organization, inside one transaction."""

    def __init__(
        self,
        connection: Connection,
        person: Person,
        now: datetime,
        projects: ProjectService,
        papers: PaperService,
    ) -> None:
        self._store = NoteRepository(connection, person.organization_id)
        self._person = person
        self._now = now
        self._projects = projects
        self._papers = papers

    def list_all(self, paper_id: str) -> Sequence[PaperNote]:
        """Return every note on a paper, newest first."""
        self._papers.find(paper_id)
        return self._store.of_paper(paper_id)

    def add(self, paper_id: str, new: CreateNoteRequest) -> PaperNote:
        """Add a note to a project paper."""
        paper = self._papers.lock(paper_id)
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
        self._store.add(note)
        logger.info("paper note added", extra={"note_id": note.id, "project_paper_id": paper.id})
        return note

    def change(self, note_id: str, changes: UpdateNoteRequest) -> PaperNote:
        """Change a note if the version matches."""
        if "version" not in changes:
            raise NoteChanged("Include the current version to change this note. Reload the page.")
        current = self._store.find(note_id, lock=True)
        if current is None:
            raise NoteNotFound("There is no such note. It may be in another organization.")
        self._require_research(current.project_id)
        if current.version != changes["version"]:
            raise NoteChanged(
                "This note changed since you opened it. Reload the page and try again."
            )
        updated = replace(
            current,
            text=changes.get("text", current.text),
            page=changes.get("page", current.page),
            version=current.version + 1,
        )
        if not self._store.save(updated, expected_version=current.version):
            raise NoteChanged(
                "This note changed since you opened it. Reload the page and try again."
            )
        logger.info("paper note changed", extra={"note_id": note_id})
        return updated

    def delete(self, note_id: str) -> None:
        """Delete a note."""
        current = self._store.find(note_id, lock=True)
        if current is None:
            raise NoteNotFound("There is no such note. It may be in another organization.")
        self._require_research(current.project_id)
        self._store.delete(note_id)
        logger.info("paper note deleted", extra={"note_id": note_id})

    def _require_research(self, project_id: str) -> None:
        self._projects.lock(project_id).require_part(Part.RESEARCH)

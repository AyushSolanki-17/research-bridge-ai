"""What a person can do with research questions."""

import logging
from collections.abc import Sequence
from dataclasses import replace
from datetime import datetime
from uuid import uuid4

from sqlalchemy import Connection

from research_bridge_server.core.identity import Person
from research_bridge_server.projects.models import Part
from research_bridge_server.projects.service import ProjectService
from research_bridge_server.questions.exceptions import (
    QuestionChanged,
    QuestionNotFound,
)
from research_bridge_server.questions.models import Question, QuestionState
from research_bridge_server.questions.repository import QuestionRepository
from research_bridge_server.questions.schemas import CreateQuestionRequest, UpdateQuestionRequest
from research_bridge_server.traceability.models import RecordKind
from research_bridge_server.traceability.service import LinkService

logger = logging.getLogger(__name__)


class QuestionService:
    """Research questions of the person's organization, inside one transaction."""

    def __init__(
        self,
        connection: Connection,
        person: Person,
        now: datetime,
        projects: ProjectService,
        links: LinkService,
    ) -> None:
        self._store = QuestionRepository(connection, person.organization_id)
        self._person = person
        self._now = now
        self._projects = projects
        self._links = links

    def list_all(self, project_id: str) -> Sequence[Question]:
        """Return every research question in a project, newest first."""
        self._projects.find(project_id)
        return self._store.list_all(project_id)

    def find(self, question_id: str) -> Question:
        """Return one research question. Raises QuestionNotFound."""
        found = self._store.find(question_id)
        if found is None:
            raise QuestionNotFound(
                "There is no such research question. It may be in another organization."
            )
        return found

    def create(self, project_id: str, new: CreateQuestionRequest) -> Question:
        """Add a research question to a project. Raises ProjectNotFound or PartTurnedOff."""
        self._require_research(project_id)
        question = Question(
            id=str(uuid4()),
            project_id=project_id,
            text=new["text"],
            state=QuestionState.OPEN,
            scope=new.get("scope", ""),
            field=new.get("field", ""),
            expected_output=new.get("expected_output", ""),
            assumptions=new.get("assumptions", ""),
            answer=None,
            answer_behind=(),
            dropped_because=None,
            version=1,
        )
        self._store.add(question, created_by=self._person.id, created_at=self._now)
        logger.info("research question created", extra={"question_id": question.id})
        return question

    def change(self, question_id: str, changes: UpdateQuestionRequest) -> Question:
        """Change a research question if the version matches."""
        if "version" not in changes:
            raise QuestionChanged(
                "Include the current version to change this research question. Reload the page."
            )
        current = self._store.find(question_id, lock=True)
        if current is None:
            raise QuestionNotFound(
                "There is no such research question. It may be in another organization."
            )
        self._require_research(current.project_id)
        if current.version != changes["version"]:
            raise QuestionChanged(
                "This research question changed since you opened it. Reload the page and try again."
            )
        updated = self._apply(current, changes)
        updated.check_state()
        if not self._store.save(updated, expected_version=current.version):
            raise QuestionChanged(
                "This research question changed since you opened it. Reload the page and try again."
            )
        logger.info("research question changed", extra={"question_id": question_id})
        return updated

    def _apply(self, current: Question, changes: UpdateQuestionRequest) -> Question:
        """Return the question as these changes leave it, one version later."""
        behind = changes.get("answer_behind")
        if behind is not None:
            self._links.require_in_project(
                current.project_id, (RecordKind.EXPERIMENT, RecordKind.RUN), behind
            )
        return replace(
            current,
            text=changes.get("text", current.text),
            state=changes.get("state", current.state),
            scope=changes.get("scope", current.scope),
            field=changes.get("field", current.field),
            expected_output=changes.get("expected_output", current.expected_output),
            assumptions=changes.get("assumptions", current.assumptions),
            answer=changes.get("answer", current.answer),
            answer_behind=current.answer_behind if behind is None else tuple(behind),
            dropped_because=changes.get("dropped_because", current.dropped_because),
            version=current.version + 1,
        )

    def require_in_project(self, project_id: str, question_id: str) -> None:
        """Raise QuestionNotFound unless the project has this research question."""
        question = self._store.find(question_id)
        if question is None or question.project_id != project_id:
            raise QuestionNotFound("There is no such research question in this project.")

    def _require_research(self, project_id: str) -> None:
        self._projects.lock(project_id).require_part(Part.RESEARCH)

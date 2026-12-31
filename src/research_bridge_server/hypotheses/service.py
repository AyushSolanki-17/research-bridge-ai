"""What a person can do with hypotheses."""

import logging
from collections.abc import Sequence
from dataclasses import replace
from datetime import datetime
from uuid import uuid4

from sqlalchemy import Connection

from research_bridge_server.core.identity import Person
from research_bridge_server.hypotheses.exceptions import HypothesisChanged, HypothesisNotFound
from research_bridge_server.hypotheses.models import Hypothesis, HypothesisState
from research_bridge_server.hypotheses.repository import HypothesisRepository
from research_bridge_server.hypotheses.schemas import (
    CreateHypothesisRequest,
    UpdateHypothesisRequest,
)
from research_bridge_server.projects.models import Part
from research_bridge_server.projects.service import ProjectService
from research_bridge_server.questions.service import QuestionService

logger = logging.getLogger(__name__)


class HypothesisService:
    """Hypotheses of the person's organization, inside one transaction."""

    def __init__(
        self,
        connection: Connection,
        person: Person,
        now: datetime,
        projects: ProjectService,
        questions: QuestionService,
    ) -> None:
        self._store = HypothesisRepository(connection, person.organization_id)
        self._person = person
        self._now = now
        self._projects = projects
        self._questions = questions

    def list_all(self, project_id: str) -> Sequence[Hypothesis]:
        """Return every hypothesis in a project, newest first."""
        self._projects.find(project_id)
        return self._store.list_all(project_id)

    def find(self, hypothesis_id: str) -> Hypothesis:
        """Return one hypothesis. Raises HypothesisNotFound."""
        found = self._store.find(hypothesis_id)
        if found is None:
            raise HypothesisNotFound(
                "There is no such hypothesis. It may be in another organization."
            )
        return found

    def create(self, project_id: str, new: CreateHypothesisRequest) -> Hypothesis:
        """Add an untested hypothesis tied to a research question in the same project."""
        self._require_research(project_id)
        self._questions.require_in_project(project_id, new["question_id"])
        hypothesis = Hypothesis(
            id=str(uuid4()),
            project_id=project_id,
            question_id=new["question_id"],
            text=new["text"],
            state=HypothesisState.UNTESTED,
            version=1,
        )
        self._store.add(hypothesis, created_by=self._person.id, created_at=self._now)
        logger.info("hypothesis created", extra={"hypothesis_id": hypothesis.id})
        return hypothesis

    def change(self, hypothesis_id: str, changes: UpdateHypothesisRequest) -> Hypothesis:
        """Change a hypothesis if the version matches."""
        if "version" not in changes:
            raise HypothesisChanged(
                "Include the current version to change this hypothesis. Reload the page."
            )
        current = self._store.find(hypothesis_id, lock=True)
        if current is None:
            raise HypothesisNotFound(
                "There is no such hypothesis. It may be in another organization."
            )
        self._require_research(current.project_id)
        if current.version != changes["version"]:
            raise HypothesisChanged(
                "This hypothesis changed since you opened it. Reload the page and try again."
            )
        updated = replace(
            current,
            text=changes.get("text", current.text),
            state=changes.get("state", current.state),
            version=current.version + 1,
        )
        if not self._store.save(updated, expected_version=current.version):
            raise HypothesisChanged(
                "This hypothesis changed since you opened it. Reload the page and try again."
            )
        logger.info("hypothesis changed", extra={"hypothesis_id": hypothesis_id})
        return updated

    def _require_research(self, project_id: str) -> None:
        self._projects.lock(project_id).require_part(Part.RESEARCH)

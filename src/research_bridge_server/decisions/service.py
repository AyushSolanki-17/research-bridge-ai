"""What a person can do with decisions."""

import logging
from collections.abc import Sequence
from datetime import datetime
from uuid import uuid4

from sqlalchemy import Connection

from research_bridge_server.core.identity import Person
from research_bridge_server.decisions.exceptions import DecisionAlreadyReplaced, DecisionNotFound
from research_bridge_server.decisions.models import Decision, RefusedOption
from research_bridge_server.decisions.repository import DecisionRepository
from research_bridge_server.decisions.schemas import CreateDecisionRequest
from research_bridge_server.projects.models import Part
from research_bridge_server.projects.service import ProjectService
from research_bridge_server.questions.service import QuestionService

logger = logging.getLogger(__name__)


class DecisionService:
    """Decisions of the person's organization, inside one transaction."""

    def __init__(
        self,
        connection: Connection,
        person: Person,
        now: datetime,
        projects: ProjectService,
        questions: QuestionService,
    ) -> None:
        self._store = DecisionRepository(connection, person.organization_id)
        self._person = person
        self._now = now
        self._projects = projects
        self._questions = questions

    def list_all(self, project_id: str) -> Sequence[Decision]:
        """Return every decision in a project, newest first."""
        self._projects.find(project_id)
        return self._store.list_all(project_id)

    def find(self, decision_id: str) -> Decision:
        """Return one decision. Raises DecisionNotFound."""
        found = self._store.find(decision_id)
        if found is None:
            raise DecisionNotFound("There is no such decision. It may be in another organization.")
        return found

    def create(self, project_id: str, new: CreateDecisionRequest) -> Decision:
        """Record a new immutable decision."""
        self._require_research(project_id)
        question_id = new.get("question_id")
        if question_id is not None:
            self._questions.require_in_project(project_id, question_id)
        decision = Decision(
            id=str(uuid4()),
            project_id=project_id,
            question_id=question_id,
            text=new["text"],
            reason=new["reason"],
            refused=_to_refused_options(new),
            decided_by=self._person.id,
            decided_on=self._now,
            replaces=None,
            replaced_by=None,
        )
        self._store.add(decision)
        logger.info("decision created", extra={"decision_id": decision.id})
        return decision

    def replace(self, decision_id: str, new: CreateDecisionRequest) -> Decision:
        """Replace an existing decision with a new one. Raises DecisionAlreadyReplaced."""
        current = self._store.find(decision_id, lock=True)
        if current is None:
            raise DecisionNotFound("There is no such decision. It may be in another organization.")
        self._require_research(current.project_id)
        if current.replaced_by is not None:
            raise DecisionAlreadyReplaced(
                "This decision was already replaced. Replace the newer decision instead."
            )
        question_id = new.get("question_id", current.question_id)
        if question_id is not None:
            self._questions.require_in_project(current.project_id, question_id)
        replacement = Decision(
            id=str(uuid4()),
            project_id=current.project_id,
            question_id=question_id,
            text=new["text"],
            reason=new["reason"],
            refused=_to_refused_options(new),
            decided_by=self._person.id,
            decided_on=self._now,
            replaces=current.id,
            replaced_by=None,
        )
        if not self._store.add(replacement):
            raise DecisionAlreadyReplaced(
                "This decision was already replaced. Replace the newer decision instead."
            )
        logger.info(
            "decision replaced",
            extra={"decision_id": replacement.id, "replaces": current.id},
        )
        return replacement

    def _require_research(self, project_id: str) -> None:
        self._projects.lock(project_id).require_part(Part.RESEARCH)


def _to_refused_options(new: CreateDecisionRequest) -> tuple[RefusedOption, ...]:
    return tuple(
        RefusedOption(option=item["option"], why=item["why"]) for item in new.get("refused", [])
    )

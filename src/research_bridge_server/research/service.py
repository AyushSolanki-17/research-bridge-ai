"""What a person can do with research questions, hypotheses and decisions."""

import logging
from collections.abc import Sequence
from datetime import datetime
from uuid import uuid4

from sqlalchemy import Connection

from research_bridge_server.core.identity import Person
from research_bridge_server.projects.models import Part
from research_bridge_server.projects.service import ProjectService
from research_bridge_server.research.exceptions import (
    DecisionAlreadyReplaced,
    DecisionNotFound,
    HypothesisNotFound,
    QuestionNotFound,
    ResearchRecordChanged,
)
from research_bridge_server.research.models import (
    Decision,
    Hypothesis,
    HypothesisState,
    Question,
    QuestionState,
    RefusedOption,
)
from research_bridge_server.research.repository import ResearchRepository
from research_bridge_server.research.schemas import (
    HypothesisChanges,
    NewDecision,
    NewHypothesis,
    NewQuestion,
    QuestionChanges,
)

logger = logging.getLogger(__name__)


class ResearchService:
    """Research records of the person's organization, inside one transaction."""

    def __init__(
        self,
        connection: Connection,
        person: Person,
        now: datetime,
        projects: ProjectService,
    ) -> None:
        self._store = ResearchRepository(connection, person.organization_id)
        self._person = person
        self._now = now
        self._projects = projects

    def list_questions(self, project_id: str) -> Sequence[Question]:
        """Return every research question in a project, newest first."""
        self._projects.find(project_id)
        return self._store.list_questions(project_id)

    def find_question(self, question_id: str) -> Question:
        """Return one research question. Raises QuestionNotFound."""
        found = self._store.find_question(question_id)
        if found is None:
            raise QuestionNotFound(
                "There is no such research question. It may be in another organization."
            )
        return found

    def create_question(self, project_id: str, new: NewQuestion) -> Question:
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
            dropped_because=None,
            version=1,
        )
        self._store.add_question(question, created_by=self._person.id, created_at=self._now)
        logger.info("research question created", extra={"question_id": question.id})
        return question

    def change_question(self, question_id: str, changes: QuestionChanges) -> Question:
        """Change a research question if the version matches."""
        if "version" not in changes:
            raise ResearchRecordChanged(
                "Include the current version to change this research question. Reload the page."
            )
        current = self._store.find_question(question_id, lock=True)
        if current is None:
            raise QuestionNotFound(
                "There is no such research question. It may be in another organization."
            )
        self._require_research(current.project_id)
        if current.version != changes["version"]:
            raise ResearchRecordChanged(
                "This research question changed since you opened it. Reload the page and try again."
            )
        updated = Question(
            id=current.id,
            project_id=current.project_id,
            text=changes.get("text", current.text),
            state=changes.get("state", current.state),
            scope=changes.get("scope", current.scope),
            field=changes.get("field", current.field),
            expected_output=changes.get("expected_output", current.expected_output),
            assumptions=changes.get("assumptions", current.assumptions),
            answer=changes.get("answer", current.answer),
            dropped_because=changes.get("dropped_because", current.dropped_because),
            version=current.version + 1,
        )
        updated.check_state()
        if not self._store.save_question(updated, expected_version=current.version):
            raise ResearchRecordChanged(
                "This research question changed since you opened it. Reload the page and try again."
            )
        logger.info("research question changed", extra={"question_id": question_id})
        return updated

    def list_hypotheses(self, project_id: str) -> Sequence[Hypothesis]:
        """Return every hypothesis in a project, newest first."""
        self._projects.find(project_id)
        return self._store.list_hypotheses(project_id)

    def find_hypothesis(self, hypothesis_id: str) -> Hypothesis:
        """Return one hypothesis. Raises HypothesisNotFound."""
        found = self._store.find_hypothesis(hypothesis_id)
        if found is None:
            raise HypothesisNotFound(
                "There is no such hypothesis. It may be in another organization."
            )
        return found

    def create_hypothesis(self, project_id: str, new: NewHypothesis) -> Hypothesis:
        """Add an untested hypothesis tied to a research question in the same project."""
        self._require_research(project_id)
        self._require_question_in_project(project_id, new["question_id"])
        hypothesis = Hypothesis(
            id=str(uuid4()),
            project_id=project_id,
            question_id=new["question_id"],
            text=new["text"],
            state=HypothesisState.UNTESTED,
            version=1,
        )
        self._store.add_hypothesis(hypothesis, created_by=self._person.id, created_at=self._now)
        logger.info("hypothesis created", extra={"hypothesis_id": hypothesis.id})
        return hypothesis

    def change_hypothesis(self, hypothesis_id: str, changes: HypothesisChanges) -> Hypothesis:
        """Change a hypothesis if the version matches."""
        if "version" not in changes:
            raise ResearchRecordChanged(
                "Include the current version to change this hypothesis. Reload the page."
            )
        current = self._store.find_hypothesis(hypothesis_id, lock=True)
        if current is None:
            raise HypothesisNotFound(
                "There is no such hypothesis. It may be in another organization."
            )
        self._require_research(current.project_id)
        if current.version != changes["version"]:
            raise ResearchRecordChanged(
                "This hypothesis changed since you opened it. Reload the page and try again."
            )
        updated = Hypothesis(
            id=current.id,
            project_id=current.project_id,
            question_id=current.question_id,
            text=changes.get("text", current.text),
            state=changes.get("state", current.state),
            version=current.version + 1,
        )
        if not self._store.save_hypothesis(updated, expected_version=current.version):
            raise ResearchRecordChanged(
                "This hypothesis changed since you opened it. Reload the page and try again."
            )
        logger.info("hypothesis changed", extra={"hypothesis_id": hypothesis_id})
        return updated

    def list_decisions(self, project_id: str) -> Sequence[Decision]:
        """Return every decision in a project, newest first."""
        self._projects.find(project_id)
        return self._store.list_decisions(project_id)

    def find_decision(self, decision_id: str) -> Decision:
        """Return one decision. Raises DecisionNotFound."""
        found = self._store.find_decision(decision_id)
        if found is None:
            raise DecisionNotFound("There is no such decision. It may be in another organization.")
        return found

    def create_decision(self, project_id: str, new: NewDecision) -> Decision:
        """Record a new immutable decision."""
        self._require_research(project_id)
        question_id = new.get("question_id")
        if question_id is not None:
            self._require_question_in_project(project_id, question_id)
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
        self._store.add_decision(decision)
        logger.info("decision created", extra={"decision_id": decision.id})
        return decision

    def replace_decision(self, decision_id: str, new: NewDecision) -> Decision:
        """Replace an existing decision with a new one. Raises DecisionAlreadyReplaced."""
        current = self._store.find_decision(decision_id, lock=True)
        if current is None:
            raise DecisionNotFound("There is no such decision. It may be in another organization.")
        self._require_research(current.project_id)
        if current.replaced_by is not None:
            raise DecisionAlreadyReplaced(
                "This decision was already replaced. Replace the newer decision instead."
            )
        question_id = new.get("question_id", current.question_id)
        if question_id is not None:
            self._require_question_in_project(current.project_id, question_id)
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
        if not self._store.add_decision(replacement):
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

    def _require_question_in_project(self, project_id: str, question_id: str) -> None:
        question = self._store.find_question(question_id)
        if question is None or question.project_id != project_id:
            raise QuestionNotFound("There is no such research question in this project.")


def _to_refused_options(new: NewDecision) -> tuple[RefusedOption, ...]:
    return tuple(
        RefusedOption(option=item["option"], why=item["why"]) for item in new.get("refused", [])
    )

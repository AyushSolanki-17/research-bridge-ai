"""The web addresses of research questions, hypotheses and decisions."""

from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from research_bridge_server.core.dependencies import CurrentPerson, CurrentTime, RequestTransaction
from research_bridge_server.projects.router import Projects
from research_bridge_server.research.models import (
    Decision,
    Hypothesis,
    HypothesisState,
    Question,
    QuestionState,
    RefusedOption,
)
from research_bridge_server.research.schemas import (
    HypothesisChanges,
    NewDecision,
    NewHypothesis,
    NewQuestion,
    QuestionChanges,
)
from research_bridge_server.research.service import ResearchService

router = APIRouter(prefix="/api", tags=["research"])


class QuestionAnswer(BaseModel):
    """A research question as the web app shows it."""

    id: str
    text: str
    state: QuestionState
    scope: str
    field: str
    expected_output: str
    assumptions: str
    answer: str | None
    dropped_because: str | None
    version: int

    @classmethod
    def of(cls, question: Question) -> "QuestionAnswer":
        """Build the answer for a research question."""
        return cls(
            id=question.id,
            text=question.text,
            state=question.state,
            scope=question.scope,
            field=question.field,
            expected_output=question.expected_output,
            assumptions=question.assumptions,
            answer=question.answer,
            dropped_because=question.dropped_because,
            version=question.version,
        )


class HypothesisAnswer(BaseModel):
    """A hypothesis as the web app shows it."""

    id: str
    question_id: str
    text: str
    state: HypothesisState
    version: int

    @classmethod
    def of(cls, hypothesis: Hypothesis) -> "HypothesisAnswer":
        """Build the answer for a hypothesis."""
        return cls(
            id=hypothesis.id,
            question_id=hypothesis.question_id,
            text=hypothesis.text,
            state=hypothesis.state,
            version=hypothesis.version,
        )


class RefusedOptionAnswer(BaseModel):
    """An option that was refused and why."""

    option: str
    why: str

    @classmethod
    def of(cls, refused: RefusedOption) -> "RefusedOptionAnswer":
        """Build the answer for a refused option."""
        return cls(option=refused.option, why=refused.why)


class DecisionAnswer(BaseModel):
    """A decision as the web app shows it."""

    id: str
    question_id: str | None
    text: str
    reason: str
    refused: list[RefusedOptionAnswer]
    decided_by: str
    decided_on: datetime
    replaced_by: str | None
    replaces: str | None

    @classmethod
    def of(cls, decision: Decision) -> "DecisionAnswer":
        """Build the answer for a decision."""
        return cls(
            id=decision.id,
            question_id=decision.question_id,
            text=decision.text,
            reason=decision.reason,
            refused=[RefusedOptionAnswer.of(item) for item in decision.refused],
            decided_by=decision.decided_by,
            decided_on=decision.decided_on,
            replaced_by=decision.replaced_by,
            replaces=decision.replaces,
        )


def research_service(
    transaction: RequestTransaction, person: CurrentPerson, now: CurrentTime, projects: Projects
) -> ResearchService:
    """Give a route, or another area, the service for this request."""
    return ResearchService(transaction, person, now, projects)


type Research = Annotated[ResearchService, Depends(research_service)]


@router.get("/projects/{project_id}/questions")
def list_questions(project_id: str, research: Research) -> list[QuestionAnswer]:
    """Every research question of a project, newest first."""
    return [QuestionAnswer.of(item) for item in research.list_questions(project_id)]


@router.post("/projects/{project_id}/questions", status_code=201)
def create_question(project_id: str, new: NewQuestion, research: Research) -> QuestionAnswer:
    """Add a research question to a project."""
    return QuestionAnswer.of(research.create_question(project_id, new))


@router.get("/questions/{question_id}")
def show_question(question_id: str, research: Research) -> QuestionAnswer:
    """One research question."""
    return QuestionAnswer.of(research.find_question(question_id))


@router.patch("/questions/{question_id}")
def change_question(
    question_id: str, changes: QuestionChanges, research: Research
) -> QuestionAnswer:
    """Change only the fields that are sent."""
    return QuestionAnswer.of(research.change_question(question_id, changes))


@router.get("/projects/{project_id}/hypotheses")
def list_hypotheses(project_id: str, research: Research) -> list[HypothesisAnswer]:
    """Every hypothesis of a project, newest first."""
    return [HypothesisAnswer.of(item) for item in research.list_hypotheses(project_id)]


@router.post("/projects/{project_id}/hypotheses", status_code=201)
def create_hypothesis(project_id: str, new: NewHypothesis, research: Research) -> HypothesisAnswer:
    """Add a hypothesis to a project."""
    return HypothesisAnswer.of(research.create_hypothesis(project_id, new))


@router.patch("/hypotheses/{hypothesis_id}")
def change_hypothesis(
    hypothesis_id: str, changes: HypothesisChanges, research: Research
) -> HypothesisAnswer:
    """Change only the fields that are sent."""
    return HypothesisAnswer.of(research.change_hypothesis(hypothesis_id, changes))


@router.get("/projects/{project_id}/decisions")
def list_decisions(project_id: str, research: Research) -> list[DecisionAnswer]:
    """Every decision of a project, newest first."""
    return [DecisionAnswer.of(item) for item in research.list_decisions(project_id)]


@router.post("/projects/{project_id}/decisions", status_code=201)
def create_decision(project_id: str, new: NewDecision, research: Research) -> DecisionAnswer:
    """Record a decision."""
    return DecisionAnswer.of(research.create_decision(project_id, new))


@router.get("/decisions/{decision_id}")
def show_decision(decision_id: str, research: Research) -> DecisionAnswer:
    """One decision."""
    return DecisionAnswer.of(research.find_decision(decision_id))


@router.post("/decisions/{decision_id}/replace", status_code=201)
def replace_decision(decision_id: str, new: NewDecision, research: Research) -> DecisionAnswer:
    """Replace a decision with a new one. Both stay visible."""
    return DecisionAnswer.of(research.replace_decision(decision_id, new))

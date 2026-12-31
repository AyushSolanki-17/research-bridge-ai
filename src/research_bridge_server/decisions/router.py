"""The web addresses of decisions."""

from datetime import datetime

from fastapi import APIRouter
from pydantic import BaseModel

from research_bridge_server.decisions.dependencies import Decisions
from research_bridge_server.decisions.models import Decision, RefusedOption
from research_bridge_server.decisions.schemas import NewDecision

router = APIRouter(prefix="/api", tags=["decisions"])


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


@router.get("/projects/{project_id}/decisions")
def list_decisions(project_id: str, decisions: Decisions) -> list[DecisionAnswer]:
    """Every decision of a project, newest first."""
    return [DecisionAnswer.of(item) for item in decisions.list_all(project_id)]


@router.post("/projects/{project_id}/decisions", status_code=201)
def create_decision(project_id: str, new: NewDecision, decisions: Decisions) -> DecisionAnswer:
    """Record a decision."""
    return DecisionAnswer.of(decisions.create(project_id, new))


@router.get("/decisions/{decision_id}")
def show_decision(decision_id: str, decisions: Decisions) -> DecisionAnswer:
    """One decision."""
    return DecisionAnswer.of(decisions.find(decision_id))


@router.post("/decisions/{decision_id}/replace", status_code=201)
def replace_decision(decision_id: str, new: NewDecision, decisions: Decisions) -> DecisionAnswer:
    """Replace a decision with a new one. Both stay visible."""
    return DecisionAnswer.of(decisions.replace(decision_id, new))

"""The web addresses of hypotheses."""

from fastapi import APIRouter
from pydantic import BaseModel

from research_bridge_server.hypotheses.dependencies import Hypotheses
from research_bridge_server.hypotheses.models import Hypothesis, HypothesisState
from research_bridge_server.hypotheses.schemas import HypothesisChanges, NewHypothesis

router = APIRouter(prefix="/api", tags=["hypotheses"])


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


@router.get("/projects/{project_id}/hypotheses")
def list_hypotheses(project_id: str, hypotheses: Hypotheses) -> list[HypothesisAnswer]:
    """Every hypothesis of a project, newest first."""
    return [HypothesisAnswer.of(item) for item in hypotheses.list_all(project_id)]


@router.post("/projects/{project_id}/hypotheses", status_code=201)
def create_hypothesis(
    project_id: str, new: NewHypothesis, hypotheses: Hypotheses
) -> HypothesisAnswer:
    """Add a hypothesis to a project."""
    return HypothesisAnswer.of(hypotheses.create(project_id, new))


@router.patch("/hypotheses/{hypothesis_id}")
def change_hypothesis(
    hypothesis_id: str, changes: HypothesisChanges, hypotheses: Hypotheses
) -> HypothesisAnswer:
    """Change only the fields that are sent."""
    return HypothesisAnswer.of(hypotheses.change(hypothesis_id, changes))

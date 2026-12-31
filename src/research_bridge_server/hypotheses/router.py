"""The web addresses of hypotheses."""

from fastapi import APIRouter

from research_bridge_server.hypotheses.dependencies import Hypotheses
from research_bridge_server.hypotheses.schemas import (
    CreateHypothesisRequest,
    HypothesisResponse,
    UpdateHypothesisRequest,
)

router = APIRouter(prefix="/api", tags=["hypotheses"])


@router.get("/projects/{project_id}/hypotheses")
def list_hypotheses(project_id: str, hypotheses: Hypotheses) -> list[HypothesisResponse]:
    """Every hypothesis of a project, newest first."""
    return [HypothesisResponse.of(item) for item in hypotheses.list_all(project_id)]


@router.post("/projects/{project_id}/hypotheses", status_code=201)
def create_hypothesis(
    project_id: str, new: CreateHypothesisRequest, hypotheses: Hypotheses
) -> HypothesisResponse:
    """Add a hypothesis to a project."""
    return HypothesisResponse.of(hypotheses.create(project_id, new))


@router.patch("/hypotheses/{hypothesis_id}")
def change_hypothesis(
    hypothesis_id: str, changes: UpdateHypothesisRequest, hypotheses: Hypotheses
) -> HypothesisResponse:
    """Change only the fields that are sent."""
    return HypothesisResponse.of(hypotheses.change(hypothesis_id, changes))

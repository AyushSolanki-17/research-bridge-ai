"""The web addresses of decisions."""

from fastapi import APIRouter, Request

from research_bridge_server.core.dependencies import CurrentPerson, RequestTransaction
from research_bridge_server.decisions.dependencies import Decisions
from research_bridge_server.decisions.schemas import (
    CreateDecisionRequest,
    DecisionResponse,
    LinkedDecisionRecordResponse,
)

router = APIRouter(prefix="/api", tags=["decisions"])


def _linked_records(
    request: Request,
    transaction: RequestTransaction,
    person: CurrentPerson,
    decision_id: str,
) -> list[LinkedDecisionRecordResponse]:
    reader = getattr(request.app.state, "decision_records_for_decision", None)
    if reader is None:
        return []
    return [
        LinkedDecisionRecordResponse(**item)
        for item in reader(transaction, person.organization_id, decision_id)
    ]


@router.get("/projects/{project_id}/decisions")
def list_decisions(
    project_id: str,
    request: Request,
    transaction: RequestTransaction,
    person: CurrentPerson,
    decisions: Decisions,
) -> list[DecisionResponse]:
    """Every decision of a project, newest first."""
    return [
        DecisionResponse.of(item, _linked_records(request, transaction, person, item.id))
        for item in decisions.list_all(project_id)
    ]


@router.post("/projects/{project_id}/decisions", status_code=201)
def create_decision(
    project_id: str, new: CreateDecisionRequest, decisions: Decisions
) -> DecisionResponse:
    """Record a decision."""
    return DecisionResponse.of(decisions.create(project_id, new))


@router.get("/decisions/{decision_id}")
def show_decision(
    decision_id: str,
    request: Request,
    transaction: RequestTransaction,
    person: CurrentPerson,
    decisions: Decisions,
) -> DecisionResponse:
    """One decision."""
    return DecisionResponse.of(
        decisions.find(decision_id), _linked_records(request, transaction, person, decision_id)
    )


@router.post("/decisions/{decision_id}/replace", status_code=201)
def replace_decision(
    decision_id: str, new: CreateDecisionRequest, decisions: Decisions
) -> DecisionResponse:
    """Replace a decision with a new one. Both stay visible."""
    return DecisionResponse.of(decisions.replace(decision_id, new))

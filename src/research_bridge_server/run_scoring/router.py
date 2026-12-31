"""The web addresses of a run's private answers."""

from typing import Annotated, Any

from fastapi import APIRouter, Depends, status

from research_bridge_server.core.dependencies import CurrentPerson, RequestTransaction
from research_bridge_server.run_scoring.service import ScoringService
from research_bridge_server.runs.router import Runs

router = APIRouter(prefix="/api/runs/{run_id}/answers", tags=["runs"])


def _scoring(transaction: RequestTransaction, person: CurrentPerson) -> ScoringService:
    return ScoringService(transaction, person.organization_id)


type Scoring = Annotated[ScoringService, Depends(_scoring)]


@router.get("")
def list_answers(
    run_id: str, runs: Runs, scoring: Scoring, only: str | None = None
) -> list[dict[str, Any]]:
    """List private answers for a run, optionally filtered to repeated, wrong, or missing."""
    runs.find(run_id)
    return [
        {
            "id": row.id,
            "document_id": row.document_id,
            "sequence": int(row.sequence),
            "predicted": row.predicted,
            "expected": row.expected,
            "is_right": row.is_right,
            "is_repeated": bool(row.is_repeated),
            "is_missing": bool(row.is_missing),
        }
        for row in scoring.list_answers(run_id, only)
    ]


@router.delete("", status_code=status.HTTP_204_NO_CONTENT)
def delete_answers(run_id: str, runs: Runs, scoring: Scoring) -> None:
    """Delete private answers for a run. The score and recount summary remain."""
    runs.find(run_id)
    scoring.delete_answers(run_id)

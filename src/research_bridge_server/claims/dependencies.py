"""Gives routes and other areas the claim and proof services."""

from typing import Annotated

from fastapi import Depends, Request

from research_bridge_server.claims.models import ResultProvider
from research_bridge_server.claims.proof_service import ProofService
from research_bridge_server.claims.service import ClaimService
from research_bridge_server.core.dependencies import CurrentPerson, CurrentTime, RequestTransaction
from research_bridge_server.project_papers.dependencies import Papers
from research_bridge_server.projects.dependencies import Projects
from research_bridge_server.questions.dependencies import Questions


def get_result_provider(request: Request, transaction: RequestTransaction) -> ResultProvider:
    """Give claims what looks up a run's result, without knowing runs."""
    provider: ResultProvider = request.app.state.result_provider(transaction)
    return provider


type Results = Annotated[ResultProvider, Depends(get_result_provider)]


def claim_service(
    transaction: RequestTransaction,
    person: CurrentPerson,
    now: CurrentTime,
    projects: Projects,
    questions: Questions,
    results: Results,
) -> ClaimService:
    """Give a route, or another area, the service for this request."""
    return ClaimService(transaction, person, now, projects, questions, results)


def proof_service(
    transaction: RequestTransaction,
    person: CurrentPerson,
    now: CurrentTime,
    projects: Projects,
    papers: Papers,
    results: Results,
) -> ProofService:
    """Give a route the service for this request."""
    return ProofService(transaction, person, now, projects, papers, results)


type Claims = Annotated[ClaimService, Depends(claim_service)]
type Proofs = Annotated[ProofService, Depends(proof_service)]

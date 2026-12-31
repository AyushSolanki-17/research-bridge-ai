"""The web addresses of claims and proofs."""

from fastapi import APIRouter, Response

from research_bridge_server.claims.dependencies import Claims, Proofs
from research_bridge_server.claims.schemas import (
    ClaimResponse,
    CreateClaimRequest,
    CreateProofRequest,
    ProofResponse,
    UpdateClaimRequest,
)
from research_bridge_server.traceability.dependencies import Links
from research_bridge_server.traceability.models import RecordKind
from research_bridge_server.traceability.schemas import TraceResponse, TraceStepResponse

router = APIRouter(prefix="/api", tags=["claims"])


@router.get("/projects/{project_id}/claims")
def list_claims(project_id: str, claims: Claims) -> list[ClaimResponse]:
    """Every claim of a project, newest first."""
    return [ClaimResponse.of(item) for item in claims.list_all(project_id)]


@router.post("/projects/{project_id}/claims", status_code=201)
def create_claim(project_id: str, new: CreateClaimRequest, claims: Claims) -> ClaimResponse:
    """Add a claim to a project."""
    return ClaimResponse.of(claims.create(project_id, new))


@router.get("/claims/{claim_id}")
def show_claim(claim_id: str, claims: Claims) -> ClaimResponse:
    """One claim with its proofs and computed flags."""
    return ClaimResponse.of(claims.find(claim_id))


@router.patch("/claims/{claim_id}")
def change_claim(claim_id: str, changes: UpdateClaimRequest, claims: Claims) -> ClaimResponse:
    """Change only the fields that are sent."""
    return ClaimResponse.of(claims.change(claim_id, changes))


@router.post("/claims/{claim_id}/proofs", status_code=201)
def add_proof(claim_id: str, new: CreateProofRequest, proofs: Proofs) -> ProofResponse:
    """Attach a proof to a claim."""
    return ProofResponse.of(proofs.add(claim_id, new))


@router.delete("/proofs/{proof_id}", status_code=204)
def delete_proof(proof_id: str, proofs: Proofs) -> Response:
    """Remove a proof from a claim."""
    proofs.delete(proof_id)
    return Response(status_code=204)


@router.post("/proofs/{proof_id}/check")
def check_proof(proof_id: str, proofs: Proofs) -> ProofResponse:
    """Confirm that a person reviewed a proof's current value."""
    return ProofResponse.of(proofs.check(proof_id))


@router.get("/claims/{claim_id}/trace")
def trace_claim(claim_id: str, claims: Claims, links: Links) -> TraceResponse:
    """Follow links from this claim through the research chain."""
    claims.find(claim_id)
    return TraceResponse(
        steps=[TraceStepResponse.of(step) for step in links.trace(RecordKind.CLAIM, claim_id)]
    )

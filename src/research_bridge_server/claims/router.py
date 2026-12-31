"""The web addresses of claims and proofs."""

from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel

from research_bridge_server.claims.models import (
    Claim,
    ClaimFlag,
    ClaimState,
    Proof,
    ProofKind,
    ProofMeaning,
    ResultProvider,
)
from research_bridge_server.claims.schemas import ClaimChanges, NewClaim, NewProof
from research_bridge_server.claims.service import ClaimService
from research_bridge_server.core.dependencies import CurrentPerson, CurrentTime, RequestTransaction
from research_bridge_server.project_papers.router import Library
from research_bridge_server.projects.router import Projects
from research_bridge_server.traceability.models import RecordKind
from research_bridge_server.traceability.router import Links, TraceAnswer, TraceStepAnswer

router = APIRouter(prefix="/api", tags=["claims"])


class ProofAnswer(BaseModel):
    """A proof as the web app shows it."""

    id: str
    kind: ProofKind
    target_id: str
    meaning: ProofMeaning
    value_when_linked: str | None
    value_now: str | None
    quote: str | None
    page: str | None
    checked_at: datetime

    @classmethod
    def of(cls, proof: Proof) -> "ProofAnswer":
        """Build the answer for a proof."""
        return cls(
            id=proof.id,
            kind=proof.kind,
            target_id=proof.target_id,
            meaning=proof.meaning,
            value_when_linked=proof.value_when_linked,
            value_now=proof.value_now,
            quote=proof.quote,
            page=proof.page,
            checked_at=proof.checked_at,
        )


class ClaimAnswer(BaseModel):
    """A claim as the web app shows it."""

    id: str
    text: str
    question_id: str | None
    state: ClaimState
    flags: list[ClaimFlag]
    proofs: list[ProofAnswer]
    version: int
    suggested_by: str | None

    @classmethod
    def of(cls, claim: Claim) -> "ClaimAnswer":
        """Build the answer for a claim."""
        return cls(
            id=claim.id,
            text=claim.text,
            question_id=claim.question_id,
            state=claim.state,
            flags=list(claim.flags),
            proofs=[ProofAnswer.of(proof) for proof in claim.proofs],
            version=claim.version,
            suggested_by=claim.suggested_by,
        )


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
    library: Library,
    results: Results,
) -> ClaimService:
    """Give a route, or another area, the service for this request."""
    return ClaimService(transaction, person, now, projects, library, results)


type Claims = Annotated[ClaimService, Depends(claim_service)]


@router.get("/projects/{project_id}/claims")
def list_claims(project_id: str, claims: Claims) -> list[ClaimAnswer]:
    """Every claim of a project, newest first."""
    return [ClaimAnswer.of(item) for item in claims.list_all(project_id)]


@router.post("/projects/{project_id}/claims", status_code=201)
def create_claim(project_id: str, new: NewClaim, claims: Claims) -> ClaimAnswer:
    """Add a claim to a project."""
    return ClaimAnswer.of(claims.create(project_id, new))


@router.get("/claims/{claim_id}")
def show_claim(claim_id: str, claims: Claims) -> ClaimAnswer:
    """One claim with its proofs and computed flags."""
    return ClaimAnswer.of(claims.find(claim_id))


@router.patch("/claims/{claim_id}")
def change_claim(claim_id: str, changes: ClaimChanges, claims: Claims) -> ClaimAnswer:
    """Change only the fields that are sent."""
    return ClaimAnswer.of(claims.change(claim_id, changes))


@router.post("/claims/{claim_id}/proofs", status_code=201)
def add_proof(claim_id: str, new: NewProof, claims: Claims) -> ProofAnswer:
    """Attach a proof to a claim."""
    return ProofAnswer.of(claims.add_proof(claim_id, new))


@router.delete("/proofs/{proof_id}", status_code=204)
def delete_proof(proof_id: str, claims: Claims) -> Response:
    """Remove a proof from a claim."""
    claims.delete_proof(proof_id)
    return Response(status_code=204)


@router.post("/proofs/{proof_id}/check")
def check_proof(proof_id: str, claims: Claims) -> ProofAnswer:
    """Confirm that a person reviewed a proof's current value."""
    return ProofAnswer.of(claims.check_proof(proof_id))


@router.get("/claims/{claim_id}/trace")
def trace_claim(claim_id: str, claims: Claims, links: Links) -> TraceAnswer:
    """Follow links from this claim through the research chain."""
    claims.find(claim_id)
    return TraceAnswer(
        steps=[TraceStepAnswer.of(step) for step in links.trace(RecordKind.CLAIM, claim_id)]
    )

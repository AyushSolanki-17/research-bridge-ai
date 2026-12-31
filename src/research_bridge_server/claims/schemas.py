"""Requests and responses of claims."""

from datetime import datetime
from typing import NotRequired, TypedDict

from pydantic import BaseModel, with_config

from research_bridge_server.claims.models import (
    Claim,
    ClaimFlag,
    ClaimState,
    Proof,
    ProofKind,
    ProofMeaning,
)
from research_bridge_server.core.schemas import STRICT, Name, RequiredText


@with_config(STRICT)
class CreateClaimRequest(TypedDict):
    """A new claim in a project."""

    text: RequiredText
    question_id: NotRequired[RequiredText | None]


@with_config(STRICT)
class UpdateClaimRequest(TypedDict, total=False):
    """Only the fields to change on a claim, with its current version. Flags cannot be set."""

    text: RequiredText
    question_id: RequiredText | None
    state: ClaimState
    version: int


@with_config(STRICT)
class CreateProofRequest(TypedDict):
    """A proof attached to a claim."""

    kind: ProofKind
    target_id: RequiredText
    meaning: ProofMeaning
    quote: NotRequired[RequiredText | None]
    page: NotRequired[Name | None]


class ProofResponse(BaseModel):
    """A proof as a caller gets it."""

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
    def of(cls, proof: Proof) -> "ProofResponse":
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


class ClaimResponse(BaseModel):
    """A claim as a caller gets it."""

    id: str
    text: str
    question_id: str | None
    state: ClaimState
    flags: list[ClaimFlag]
    proofs: list[ProofResponse]
    version: int
    suggested_by: str | None

    @classmethod
    def of(cls, claim: Claim) -> "ClaimResponse":
        """Build the answer for a claim."""
        return cls(
            id=claim.id,
            text=claim.text,
            question_id=claim.question_id,
            state=claim.state,
            flags=list(claim.flags),
            proofs=[ProofResponse.of(proof) for proof in claim.proofs],
            version=claim.version,
            suggested_by=claim.suggested_by,
        )

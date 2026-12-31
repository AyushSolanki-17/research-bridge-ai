"""What a person or program sends to create or update claims and proofs."""

from typing import NotRequired, TypedDict

from pydantic import with_config

from research_bridge_server.claims.models import ClaimState, ProofKind, ProofMeaning
from research_bridge_server.core.schemas import STRICT, Name, RequiredText


@with_config(STRICT)
class NewClaim(TypedDict):
    """A new claim in a project."""

    text: RequiredText
    question_id: NotRequired[RequiredText | None]


@with_config(STRICT)
class ClaimChanges(TypedDict, total=False):
    """Only the fields to change on a claim, with its current version. Flags cannot be set."""

    text: RequiredText
    question_id: RequiredText | None
    state: ClaimState
    version: int


@with_config(STRICT)
class NewProof(TypedDict):
    """A proof attached to a claim."""

    kind: ProofKind
    target_id: RequiredText
    meaning: ProofMeaning
    quote: NotRequired[RequiredText | None]
    page: NotRequired[Name | None]

"""Manuscripts, sections, authors and readiness checks."""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from enum import StrEnum

from research_bridge_server.claims.models import Claim, ClaimFlag


class ManuscriptState(StrEnum):
    """Where a manuscript stands."""

    WRITING = "writing"
    SENT = "sent"
    ACCEPTED = "accepted"
    REJECTED = "rejected"


class SectionState(StrEnum):
    """Where a section stands."""

    NOT_STARTED = "not_started"
    DRAFT = "draft"
    READY = "ready"


@dataclass(frozen=True, slots=True)
class ManuscriptSection:
    """One section of a paper plan and the claims placed in it."""

    id: str
    name: str
    order: int
    state: SectionState
    claims: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class ManuscriptAuthor:
    """One author listed on a manuscript. Never log names."""

    id: str
    name: str
    order: int
    role: str


@dataclass(frozen=True, slots=True)
class CheckCount:
    """One readiness check count."""

    reason: str
    count: int


@dataclass(frozen=True, slots=True)
class Manuscript:
    """A paper plan with sections, authors, milestone deadline and checks."""

    id: str
    project_id: str
    title: str
    venue: str
    state: ManuscriptState
    sections: tuple[ManuscriptSection, ...]
    authors: tuple[ManuscriptAuthor, ...]
    deadline: date | None
    to_check: tuple[CheckCount, ...]
    version: int


def count_checks(
    claims: Sequence[Claim], sections: Sequence[ManuscriptSection]
) -> tuple[CheckCount, ...]:
    """Count what the authors should look at before they send the manuscript."""
    placed = {claim_id for section in sections for claim_id in section.claims}
    needs_check = {
        "flagged_claims": lambda claim: bool(claim.flags),
        "claims_without_proof": lambda claim: ClaimFlag.NO_PROOF in claim.flags,
        "claims_in_no_section": lambda claim: claim.id not in placed,
        "claims_on_one_run": lambda claim: ClaimFlag.ONLY_ONE_RUN in claim.flags,
    }
    return tuple(
        CheckCount(reason=reason, count=sum(map(check, claims)))
        for reason, check in needs_check.items()
    )

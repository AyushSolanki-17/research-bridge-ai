"""Claims, proofs, result provider interface, and server-computed flags."""

from collections.abc import Collection, Mapping
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from typing import Protocol


class ClaimState(StrEnum):
    """Lifecycle state of a claim."""

    DRAFT = "draft"
    SUPPORTED = "supported"
    DISPUTED = "disputed"
    WITHDRAWN = "withdrawn"


class ProofKind(StrEnum):
    """What kind of evidence backs a proof."""

    PAPER = "paper"
    RUN = "run"


class ProofMeaning(StrEnum):
    """Whether a proof supports or opposes a claim."""

    SUPPORTS = "supports"
    PARTLY_SUPPORTS = "partly_supports"
    SPEAKS_AGAINST = "speaks_against"


class ClaimFlag(StrEnum):
    """Server-computed warnings on a claim."""

    NO_PROOF = "no_proof"
    RESULT_CHANGED = "result_changed"
    PAPER_RETRACTED = "paper_retracted"
    CODE_NOT_COMMITTED = "code_not_committed"
    ONLY_ONE_RUN = "only_one_run"
    REPORTED_BY_AGENT = "reported_by_agent"
    SPEAKS_AGAINST = "speaks_against"


@dataclass(frozen=True, slots=True)
class RunResult:
    """A result value and its provenance returned by a ResultProvider."""

    value: str
    source: str
    code_committed: bool = True
    run_count: int = 1
    reported_by_agent: bool = False
    results_file_attached: bool = True


class ResultProvider(Protocol):
    """What tells claims the current value and origin of run results."""

    def current(
        self, organization_id: str, project_ids: Collection[str], target_ids: Collection[str]
    ) -> Mapping[str, RunResult]:
        """Return each result that exists in these projects, by its ID."""
        ...


class NoRunsProvider:
    """Knows no results. For work that never reads a proof."""

    def current(
        self, organization_id: str, project_ids: Collection[str], target_ids: Collection[str]
    ) -> Mapping[str, RunResult]:
        """Return nothing."""
        return {}


@dataclass(frozen=True, slots=True)
class Proof:
    """One piece of evidence linked to a claim."""

    id: str
    project_id: str
    claim_id: str
    kind: ProofKind
    target_id: str
    meaning: ProofMeaning
    value_when_linked: str | None
    value_now: str | None
    quote: str | None
    page: str | None
    checked_at: datetime


@dataclass(frozen=True, slots=True)
class Claim:
    """A claim backed by proofs and server-computed flags."""

    id: str
    project_id: str
    text: str
    question_id: str | None
    state: ClaimState
    flags: tuple[ClaimFlag, ...]
    proofs: tuple[Proof, ...]
    version: int
    suggested_by: str | None
    """The agent that suggested it. The person who accepted it is its author."""
    created_at: datetime


MAX_QUOTE_WORDS = 75


def count_words(text: str) -> int:
    """Count whitespace-separated words in a quote."""
    return len(text.split())

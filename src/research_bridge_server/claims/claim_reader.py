"""Builds claims with their proofs and warnings, asking once for everything they need."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from sqlalchemy import Row

from research_bridge_server.claims.models import (
    Claim,
    ClaimFlag,
    ClaimState,
    Proof,
    ProofKind,
    ProofMeaning,
    ResultProvider,
    RunResult,
)
from research_bridge_server.claims.proof_repository import ProofRepository


@dataclass(frozen=True, slots=True)
class _Evidence:
    """What the proofs point at, as it is now."""

    results: Mapping[str, RunResult]
    retracted_papers: set[str]


class ClaimReader:
    """Turns claim rows of one organization into claims."""

    def __init__(
        self, proofs: ProofRepository, results: ResultProvider, organization_id: str
    ) -> None:
        self._proofs = proofs
        self._results = results
        self._organization_id = organization_id

    def build(self, claim_rows: Sequence[Row[tuple[Any, ...]]]) -> list[Claim]:
        """Return the claims in the order of their rows."""
        if not claim_rows:
            return []
        proofs = self._proofs.of_claims([row.id for row in claim_rows])
        evidence = self._read_evidence([proof for group in proofs.values() for proof in group])
        return [_to_claim(row, proofs.get(row.id, []), evidence) for row in claim_rows]

    def _read_evidence(self, proof_rows: Sequence[Row[tuple[Any, ...]]]) -> _Evidence:
        runs = [row for row in proof_rows if row.kind == ProofKind.RUN]
        papers = {row.target_id for row in proof_rows if row.kind == ProofKind.PAPER}
        return _Evidence(
            results=self._results.current(
                self._organization_id,
                {row.project_id for row in runs},
                {row.target_id for row in runs},
            ),
            retracted_papers=self._proofs.retracted_papers(papers) if papers else set(),
        )


def to_proof(row: Row[tuple[Any, ...]], value_now: str | None) -> Proof:
    """Build a proof from its row and the value its result has now."""
    return Proof(
        id=row.id,
        project_id=row.project_id,
        claim_id=row.claim_id,
        kind=ProofKind(row.kind),
        target_id=row.target_id,
        meaning=ProofMeaning(row.meaning),
        value_when_linked=row.value_when_linked,
        value_now=value_now,
        quote=row.quote,
        page=row.page,
        checked_at=row.checked_at,
    )


def _to_claim(
    row: Row[tuple[Any, ...]], proof_rows: Sequence[Row[tuple[Any, ...]]], evidence: _Evidence
) -> Claim:
    flags = set() if proof_rows else {ClaimFlag.NO_PROOF}
    proofs = []
    for proof_row in proof_rows:
        result = evidence.results.get(proof_row.target_id)
        proof = to_proof(
            proof_row, result.value if result and proof_row.kind == ProofKind.RUN else None
        )
        flags |= _flags_of(proof, result, evidence.retracted_papers)
        proofs.append(proof)
    return Claim(
        id=row.id,
        project_id=row.project_id,
        text=row.text,
        question_id=row.question_id,
        state=ClaimState(row.state),
        flags=tuple(flag for flag in ClaimFlag if flag in flags),
        proofs=tuple(proofs),
        version=row.version,
        suggested_by=row.suggested_by,
        created_at=row.created_at,
    )


def _flags_of(proof: Proof, result: RunResult | None, retracted_papers: set[str]) -> set[ClaimFlag]:
    is_run = proof.kind is ProofKind.RUN and result is not None
    checks = {
        ClaimFlag.SPEAKS_AGAINST: proof.meaning is ProofMeaning.SPEAKS_AGAINST,
        ClaimFlag.PAPER_RETRACTED: (
            proof.kind is ProofKind.PAPER and proof.target_id in retracted_papers
        ),
    }
    if is_run and result is not None:
        checks |= {
            ClaimFlag.RESULT_CHANGED: result.value != proof.value_when_linked,
            ClaimFlag.CODE_NOT_COMMITTED: not result.code_committed,
            ClaimFlag.ONLY_ONE_RUN: result.run_count == 1,
            ClaimFlag.REPORTED_BY_AGENT: result.reported_by_agent,
        }
    return {flag for flag, applies in checks.items() if applies}

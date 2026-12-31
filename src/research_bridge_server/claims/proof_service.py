"""What a person can do with the proofs of a claim."""

import logging
from dataclasses import replace
from datetime import datetime
from uuid import uuid4

from sqlalchemy import Connection

from research_bridge_server.claims.claim_reader import to_proof
from research_bridge_server.claims.exceptions import (
    ClaimNotFound,
    ProofInvalid,
    ProofNotFound,
    ProofTargetNotFound,
    UnverifiedAgentNumber,
)
from research_bridge_server.claims.models import (
    MAX_QUOTE_WORDS,
    Proof,
    ProofKind,
    ProofMeaning,
    ResultProvider,
    RunResult,
    count_words,
)
from research_bridge_server.claims.proof_repository import ProofRepository
from research_bridge_server.claims.repository import ClaimRepository
from research_bridge_server.claims.schemas import CreateProofRequest
from research_bridge_server.core.identity import Person
from research_bridge_server.project_papers.service import PaperService
from research_bridge_server.projects.models import Part
from research_bridge_server.projects.service import ProjectService

logger = logging.getLogger(__name__)


class ProofService:
    """Proofs of the person's organization, inside one transaction."""

    def __init__(
        self,
        connection: Connection,
        person: Person,
        now: datetime,
        projects: ProjectService,
        papers: PaperService,
        results: ResultProvider,
    ) -> None:
        self._store = ProofRepository(connection, person.organization_id)
        self._claims = ClaimRepository(connection, person.organization_id)
        self._person = person
        self._now = now
        self._projects = projects
        self._papers = papers
        self._results = results

    def add(self, claim_id: str, new: CreateProofRequest) -> Proof:
        """Attach a paper or run proof to a claim."""
        claim_row = self._claims.find_row(claim_id, lock=True)
        if claim_row is None:
            raise ClaimNotFound("There is no such claim. It may be in another organization.")
        self._require_research(claim_row.project_id)
        kind = new["kind"]
        meaning = new["meaning"]
        value_when_linked: str | None = None
        quote = new.get("quote")
        page = new.get("page")

        if kind is ProofKind.PAPER:
            self._validate_paper_proof(claim_row.project_id, new["target_id"], quote, page)
        else:
            run_result = self._validate_run_proof(claim_row.project_id, new["target_id"], meaning)
            value_when_linked = run_result.value

        proof = Proof(
            id=str(uuid4()),
            project_id=claim_row.project_id,
            claim_id=claim_id,
            kind=kind,
            target_id=new["target_id"],
            meaning=meaning,
            value_when_linked=value_when_linked,
            value_now=value_when_linked,
            quote=quote,
            page=page,
            checked_at=self._now,
        )
        self._store.add(proof, created_by=self._person.id, at=self._now)
        logger.info("claim proof added", extra={"proof_id": proof.id, "claim_id": claim_id})
        return proof

    def delete(self, proof_id: str) -> None:
        """Remove a proof from a claim."""
        row = self._store.find_row(proof_id, lock=True)
        if row is None:
            raise ProofNotFound("There is no such proof. It may be in another organization.")
        self._require_research(row.project_id)
        self._store.delete(proof_id)
        logger.info("claim proof deleted", extra={"proof_id": proof_id})

    def check(self, proof_id: str) -> Proof:
        """Mark a proof as checked against its current value."""
        row = self._store.find_row(proof_id, lock=True)
        if row is None:
            raise ProofNotFound("There is no such proof. It may be in another organization.")
        self._require_research(row.project_id)
        proof = to_proof(row, row.value_when_linked)
        if proof.kind is ProofKind.RUN:
            result = self._find_result(proof.project_id, proof.target_id)
            if result is not None:
                proof = replace(proof, value_now=result.value)
        self._store.mark_checked(proof_id, value_when_linked=proof.value_now, checked_at=self._now)
        logger.info("claim proof checked", extra={"proof_id": proof_id})
        return replace(proof, value_when_linked=proof.value_now, checked_at=self._now)

    def _validate_paper_proof(
        self, project_id: str, paper_id: str, quote: str | None, page: str | None
    ) -> None:
        paper = self._papers.find(paper_id)
        if paper.project_id != project_id:
            raise ProofTargetNotFound("There is no such paper in this project.")
        if not (page and page.strip()):
            raise ProofInvalid("A paper proof needs a page number.")
        if not (quote and quote.strip()):
            raise ProofInvalid("A paper proof needs a quote.")
        if count_words(quote) > MAX_QUOTE_WORDS:
            raise ProofInvalid(f"A paper quote may have at most {MAX_QUOTE_WORDS} words.")

    def _validate_run_proof(
        self, project_id: str, target_id: str, meaning: ProofMeaning
    ) -> RunResult:
        run_result = self._find_result(project_id, target_id)
        if run_result is None:
            raise ProofTargetNotFound("There is no such run result in this project.")
        supports = meaning in (ProofMeaning.SUPPORTS, ProofMeaning.PARTLY_SUPPORTS)
        if supports and run_result.reported_by_agent and not run_result.results_file_attached:
            raise UnverifiedAgentNumber(
                "A number reported by an agent cannot support a claim until its results file "
                "is attached."
            )
        return run_result

    def _find_result(self, project_id: str, target_id: str) -> RunResult | None:
        found = self._results.current(self._person.organization_id, [project_id], [target_id])
        return found.get(target_id)

    def _require_research(self, project_id: str) -> None:
        self._projects.lock(project_id).require_part(Part.RESEARCH)

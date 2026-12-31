"""What a person can do with claims and proofs."""

import logging
from collections.abc import Sequence
from datetime import datetime
from typing import Any
from uuid import uuid4

from sqlalchemy import Connection, Row

from research_bridge_server.claims.exceptions import (
    ClaimChanged,
    ClaimNotFound,
    ProofInvalid,
    ProofNotFound,
    ProofTargetNotFound,
    UnverifiedAgentNumber,
)
from research_bridge_server.claims.models import (
    MAX_QUOTE_WORDS,
    Claim,
    ClaimFlag,
    ClaimState,
    Proof,
    ProofKind,
    ProofMeaning,
    ResultProvider,
    RunResult,
    count_words,
)
from research_bridge_server.claims.repository import ClaimRepository
from research_bridge_server.claims.schemas import ClaimChanges, NewClaim, NewProof
from research_bridge_server.core.identity import Person
from research_bridge_server.project_papers.service import LibraryService
from research_bridge_server.projects.models import Part
from research_bridge_server.projects.service import ProjectService
from research_bridge_server.research.exceptions import QuestionNotFound

logger = logging.getLogger(__name__)


class ClaimService:
    """Claims and proofs of the person's organization, inside one transaction."""

    def __init__(
        self,
        connection: Connection,
        person: Person,
        now: datetime,
        projects: ProjectService,
        library: LibraryService,
        results: ResultProvider,
    ) -> None:
        self._store = ClaimRepository(connection, person.organization_id)
        self._organization_id = person.organization_id
        self._person = person
        self._now = now
        self._projects = projects
        self._library = library
        self._results = results

    def list_all(self, project_id: str) -> Sequence[Claim]:
        """Return every claim in a project with proofs and computed flags."""
        self._projects.find(project_id)
        claim_rows = self._store.list_claim_rows(project_id)
        proof_map = self._store.proof_rows_for_claims([row.id for row in claim_rows])
        return [self._build_claim(row, proof_map.get(row.id, [])) for row in claim_rows]

    def find(self, claim_id: str) -> Claim:
        """Return one claim with proofs and computed flags."""
        row = self._store.find_claim_row(claim_id)
        if row is None:
            raise ClaimNotFound("There is no such claim. It may be in another organization.")
        proof_rows = self._store.proof_rows_for_claims([row.id]).get(row.id, [])
        return self._build_claim(row, proof_rows)

    def create(self, project_id: str, new: NewClaim, *, suggested_by: str | None = None) -> Claim:
        """Add a claim to a project."""
        self._require_research(project_id)
        question_id = new.get("question_id")
        if question_id is not None:
            self._require_question_in_project(project_id, question_id)
        claim_id = str(uuid4())
        self._store.add_claim(
            {
                "id": claim_id,
                "project_id": project_id,
                "text": new["text"],
                "question_id": question_id,
                "state": ClaimState.DRAFT,
                "version": 1,
                "created_by": self._person.id,
                "created_at": self._now,
                "suggested_by": suggested_by,
            }
        )
        logger.info("claim created", extra={"claim_id": claim_id})
        return self.find(claim_id)

    def change(self, claim_id: str, changes: ClaimChanges) -> Claim:
        """Change a claim if the version matches."""
        if "version" not in changes:
            raise ClaimChanged("Include the current version to change this claim. Reload the page.")
        row = self._store.find_claim_row(claim_id, lock=True)
        if row is None:
            raise ClaimNotFound("There is no such claim. It may be in another organization.")
        self._require_research(row.project_id)
        if row.version != changes["version"]:
            raise ClaimChanged(
                "This claim changed since you opened it. Reload the page and try again."
            )
        question_id = changes.get("question_id", row.question_id)
        if question_id is not None:
            self._require_question_in_project(row.project_id, question_id)
        saved = self._store.save_claim(
            claim_id=claim_id,
            text=changes.get("text", row.text),
            question_id=question_id,
            state=changes.get("state", row.state),
            expected_version=row.version,
        )
        if not saved:
            raise ClaimChanged(
                "This claim changed since you opened it. Reload the page and try again."
            )
        logger.info("claim changed", extra={"claim_id": claim_id})
        return self.find(claim_id)

    def add_proof(self, claim_id: str, new: NewProof) -> Proof:
        """Attach a paper or run proof to a claim."""
        claim_row = self._store.find_claim_row(claim_id, lock=True)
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
        self._store.add_proof(proof, created_by=self._person.id, at=self._now)
        logger.info("claim proof added", extra={"proof_id": proof.id, "claim_id": claim_id})
        return proof

    def delete_proof(self, proof_id: str) -> None:
        """Remove a proof from a claim."""
        row = self._store.find_proof_row(proof_id, lock=True)
        if row is None:
            raise ProofNotFound("There is no such proof. It may be in another organization.")
        self._require_research(row.project_id)
        self._store.delete_proof(proof_id)
        logger.info("claim proof deleted", extra={"proof_id": proof_id})

    def check_proof(self, proof_id: str) -> Proof:
        """Mark a proof as checked against its current value."""
        row = self._store.find_proof_row(proof_id, lock=True)
        if row is None:
            raise ProofNotFound("There is no such proof. It may be in another organization.")
        self._require_research(row.project_id)
        value_now = row.value_when_linked
        if ProofKind(row.kind) is ProofKind.RUN:
            current = self._results.lookup(self._organization_id, row.project_id, row.target_id)
            value_now = current.value if current is not None else row.value_when_linked
        self._store.check_proof(proof_id, value_when_linked=value_now, checked_at=self._now)
        logger.info("claim proof checked", extra={"proof_id": proof_id})
        return Proof(
            id=row.id,
            project_id=row.project_id,
            claim_id=row.claim_id,
            kind=ProofKind(row.kind),
            target_id=row.target_id,
            meaning=ProofMeaning(row.meaning),
            value_when_linked=value_now,
            value_now=value_now,
            quote=row.quote,
            page=row.page,
            checked_at=self._now,
        )

    def _build_claim(
        self, row: Row[tuple[Any, ...]], proof_rows: Sequence[Row[tuple[Any, ...]]]
    ) -> Claim:
        paper_ids = [p.target_id for p in proof_rows if ProofKind(p.kind) is ProofKind.PAPER]
        retracted_papers = self._store.paper_retraction_map(paper_ids)
        proofs: list[Proof] = []
        flags: set[ClaimFlag] = set()
        if not proof_rows:
            flags.add(ClaimFlag.NO_PROOF)
        for p in proof_rows:
            kind = ProofKind(p.kind)
            meaning = ProofMeaning(p.meaning)
            value_now = self._inspect_proof(p, kind, retracted_papers, flags)
            if meaning is ProofMeaning.SPEAKS_AGAINST:
                flags.add(ClaimFlag.SPEAKS_AGAINST)
            proofs.append(
                Proof(
                    id=p.id,
                    project_id=p.project_id,
                    claim_id=p.claim_id,
                    kind=kind,
                    target_id=p.target_id,
                    meaning=meaning,
                    value_when_linked=p.value_when_linked,
                    value_now=value_now,
                    quote=p.quote,
                    page=p.page,
                    checked_at=p.checked_at,
                )
            )
        ordered_flags = tuple(flag for flag in ClaimFlag if flag in flags)
        return Claim(
            id=row.id,
            project_id=row.project_id,
            text=row.text,
            question_id=row.question_id,
            state=ClaimState(row.state),
            flags=ordered_flags,
            proofs=tuple(proofs),
            version=row.version,
            suggested_by=row.suggested_by,
            created_at=row.created_at,
        )

    def _inspect_proof(
        self,
        proof_row: Row[tuple[Any, ...]],
        kind: ProofKind,
        retracted_papers: dict[str, bool],
        flags: set[ClaimFlag],
    ) -> str | None:
        if kind is ProofKind.PAPER:
            if retracted_papers.get(proof_row.target_id):
                flags.add(ClaimFlag.PAPER_RETRACTED)
            return None
        current = self._results.lookup(
            self._organization_id, proof_row.project_id, proof_row.target_id
        )
        if current is None:
            return None
        if current.value != proof_row.value_when_linked:
            flags.add(ClaimFlag.RESULT_CHANGED)
        if not current.code_committed:
            flags.add(ClaimFlag.CODE_NOT_COMMITTED)
        if current.run_count == 1:
            flags.add(ClaimFlag.ONLY_ONE_RUN)
        if current.reported_by_agent:
            flags.add(ClaimFlag.REPORTED_BY_AGENT)
        return current.value

    def _validate_paper_proof(
        self, project_id: str, paper_id: str, quote: str | None, page: str | None
    ) -> None:
        paper = self._library.find_paper(paper_id)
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
        run_result = self._results.lookup(self._organization_id, project_id, target_id)
        if run_result is None:
            raise ProofTargetNotFound("There is no such run result in this project.")
        supports = meaning in (ProofMeaning.SUPPORTS, ProofMeaning.PARTLY_SUPPORTS)
        if supports and run_result.reported_by_agent and not run_result.results_file_attached:
            raise UnverifiedAgentNumber(
                "A number reported by an agent cannot support a claim until its results file "
                "is attached."
            )
        return run_result

    def _require_research(self, project_id: str) -> None:
        self._projects.lock(project_id).require_part(Part.RESEARCH)

    def _require_question_in_project(self, project_id: str, question_id: str) -> None:
        if not self._store.question_exists(project_id, question_id):
            raise QuestionNotFound("There is no such research question in this project.")

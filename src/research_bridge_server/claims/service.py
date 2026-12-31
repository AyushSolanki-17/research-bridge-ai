"""What a person can do with claims."""

import logging
from collections.abc import Collection, Sequence
from datetime import datetime
from uuid import uuid4

from sqlalchemy import Connection

from research_bridge_server.claims.claim_reader import ClaimReader
from research_bridge_server.claims.exceptions import ClaimChanged, ClaimNotFound
from research_bridge_server.claims.models import Claim, ClaimState, ResultProvider
from research_bridge_server.claims.proof_repository import ProofRepository
from research_bridge_server.claims.repository import ClaimRepository
from research_bridge_server.claims.schemas import CreateClaimRequest, UpdateClaimRequest
from research_bridge_server.core.identity import Person
from research_bridge_server.projects.models import Part
from research_bridge_server.projects.service import ProjectService
from research_bridge_server.questions.service import QuestionService

logger = logging.getLogger(__name__)


class ClaimService:
    """Claims of the person's organization, inside one transaction."""

    def __init__(
        self,
        connection: Connection,
        person: Person,
        now: datetime,
        projects: ProjectService,
        questions: QuestionService,
        results: ResultProvider,
    ) -> None:
        organization_id = person.organization_id
        self._store = ClaimRepository(connection, organization_id)
        self._reader = ClaimReader(
            ProofRepository(connection, organization_id), results, organization_id
        )
        self._person = person
        self._now = now
        self._projects = projects
        self._questions = questions

    def list_all(self, project_id: str) -> Sequence[Claim]:
        """Return every claim in a project with proofs and computed flags."""
        self._projects.find(project_id)
        return self._reader.build(self._store.list_rows([project_id]))

    def list_flagged(self, project_ids: Collection[str]) -> Sequence[Claim]:
        """Return the claims of these projects that have a warning and are not withdrawn."""
        rows = self._store.list_rows(project_ids)
        in_use = [row for row in rows if row.state != ClaimState.WITHDRAWN]
        return [claim for claim in self._reader.build(in_use) if claim.flags]

    def find(self, claim_id: str) -> Claim:
        """Return one claim with proofs and computed flags."""
        row = self._store.find_row(claim_id)
        if row is None:
            raise ClaimNotFound("There is no such claim. It may be in another organization.")
        return self._reader.build([row])[0]

    def require_in_project(self, project_id: str, claim_ids: Collection[str]) -> None:
        """Raise ClaimNotFound unless the project has all of these claims."""
        wanted = set(claim_ids)
        if self._store.count_in_project(project_id, wanted) != len(wanted):
            raise ClaimNotFound("There is no such claim in this project.")

    def create(
        self, project_id: str, new: CreateClaimRequest, *, suggested_by: str | None = None
    ) -> Claim:
        """Add a claim to a project."""
        self._require_research(project_id)
        question_id = new.get("question_id")
        if question_id is not None:
            self._questions.require_in_project(project_id, question_id)
        claim_id = str(uuid4())
        self._store.add(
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

    def change(self, claim_id: str, changes: UpdateClaimRequest) -> Claim:
        """Change a claim if the version matches."""
        if "version" not in changes:
            raise ClaimChanged("Include the current version to change this claim. Reload the page.")
        row = self._store.find_row(claim_id, lock=True)
        if row is None:
            raise ClaimNotFound("There is no such claim. It may be in another organization.")
        self._require_research(row.project_id)
        if row.version != changes["version"]:
            raise ClaimChanged(
                "This claim changed since you opened it. Reload the page and try again."
            )
        question_id = changes.get("question_id", row.question_id)
        if question_id is not None:
            self._questions.require_in_project(row.project_id, question_id)
        saved = self._store.save(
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

    def _require_research(self, project_id: str) -> None:
        self._projects.lock(project_id).require_part(Part.RESEARCH)

"""Reads and writes claims and proofs."""

from collections import defaultdict
from collections.abc import Sequence
from datetime import datetime
from typing import Any

from sqlalchemy import (
    Connection,
    Row,
    Select,
    delete,
    insert,
    select,
    update,
)

from research_bridge_server.claims.models import Proof, ProofKind
from research_bridge_server.database.tables.claims import claim_proofs_table, claims_table
from research_bridge_server.database.tables.project_papers import project_papers_table
from research_bridge_server.database.tables.questions import questions_table


class ClaimRepository:
    """Repository of claims and proofs. It sees only one organization."""

    def __init__(self, connection: Connection, organization_id: str) -> None:
        self._connection = connection
        self._organization_id = organization_id

    def list_claim_rows(self, project_id: str) -> Sequence[Row[tuple[Any, ...]]]:
        """Return every claim row in a project, newest first."""
        return self._connection.execute(
            select(claims_table)
            .where(claims_table.c.organization_id == self._organization_id)
            .where(claims_table.c.project_id == project_id)
            .order_by(claims_table.c.created_at.desc(), claims_table.c.id.desc())
        ).all()

    def find_claim_row(self, claim_id: str, *, lock: bool = False) -> Row[tuple[Any, ...]] | None:
        """Return one claim row, or None if missing."""
        query: Select[tuple[Any, ...]] = (
            select(claims_table)
            .where(claims_table.c.organization_id == self._organization_id)
            .where(claims_table.c.id == claim_id)
        )
        return self._connection.execute(query.with_for_update() if lock else query).first()

    def add_claim(self, values: dict[str, object]) -> None:
        """Insert a new claim."""
        self._connection.execute(
            insert(claims_table).values(organization_id=self._organization_id, **values)
        )

    def save_claim(
        self,
        claim_id: str,
        text: str,
        question_id: str | None,
        state: str,
        expected_version: int,
    ) -> bool:
        """Update a claim if its version matches."""
        result = self._connection.execute(
            update(claims_table)
            .where(claims_table.c.organization_id == self._organization_id)
            .where(claims_table.c.id == claim_id)
            .where(claims_table.c.version == expected_version)
            .values(
                text=text,
                question_id=question_id,
                state=state,
                version=expected_version + 1,
            )
        )
        return result.rowcount == 1

    def proof_rows_for_claims(
        self, claim_ids: Sequence[str]
    ) -> dict[str, list[Row[tuple[Any, ...]]]]:
        """Return proof rows grouped by claim_id."""
        if not claim_ids:
            return {}
        rows = self._connection.execute(
            select(claim_proofs_table)
            .where(claim_proofs_table.c.organization_id == self._organization_id)
            .where(claim_proofs_table.c.claim_id.in_(claim_ids))
            .order_by(claim_proofs_table.c.created_at.asc(), claim_proofs_table.c.id.asc())
        )
        grouped: dict[str, list[Row[tuple[Any, ...]]]] = defaultdict(list)
        for row in rows:
            grouped[row.claim_id].append(row)
        return grouped

    def find_proof_row(self, proof_id: str, *, lock: bool = False) -> Row[tuple[Any, ...]] | None:
        """Return one proof row, or None if missing."""
        query: Select[tuple[Any, ...]] = (
            select(claim_proofs_table)
            .where(claim_proofs_table.c.organization_id == self._organization_id)
            .where(claim_proofs_table.c.id == proof_id)
        )
        return self._connection.execute(query.with_for_update() if lock else query).first()

    def add_proof(self, proof: Proof, created_by: str, at: datetime) -> None:
        """Insert a new proof row."""
        self._connection.execute(
            insert(claim_proofs_table).values(
                id=proof.id,
                organization_id=self._organization_id,
                project_id=proof.project_id,
                claim_id=proof.claim_id,
                kind=proof.kind,
                target_id=proof.target_id,
                meaning=proof.meaning,
                value_when_linked=proof.value_when_linked,
                quote=proof.quote,
                page=proof.page,
                checked_at=at,
                created_at=at,
                created_by=created_by,
            )
        )

    def check_proof(
        self, proof_id: str, value_when_linked: str | None, checked_at: datetime
    ) -> None:
        """Record that a person checked the current value of a proof."""
        self._connection.execute(
            update(claim_proofs_table)
            .where(claim_proofs_table.c.organization_id == self._organization_id)
            .where(claim_proofs_table.c.id == proof_id)
            .values(value_when_linked=value_when_linked, checked_at=checked_at)
        )

    def delete_proof(self, proof_id: str) -> None:
        """Delete one proof row."""
        self._connection.execute(
            delete(claim_proofs_table)
            .where(claim_proofs_table.c.organization_id == self._organization_id)
            .where(claim_proofs_table.c.id == proof_id)
        )

    def question_exists(self, project_id: str, question_id: str) -> bool:
        """Return True if the research question belongs to this project."""
        found = self._connection.scalar(
            select(questions_table.c.id)
            .where(questions_table.c.organization_id == self._organization_id)
            .where(questions_table.c.project_id == project_id)
            .where(questions_table.c.id == question_id)
        )
        return found is not None

    def paper_retraction_map(self, paper_ids: Sequence[str]) -> dict[str, bool]:
        """Return whether each project paper is marked retracted."""
        if not paper_ids:
            return {}
        rows = self._connection.execute(
            select(project_papers_table.c.id, project_papers_table.c.retracted)
            .where(project_papers_table.c.organization_id == self._organization_id)
            .where(project_papers_table.c.id.in_(paper_ids))
        )
        return {row.id: bool(row.retracted) for row in rows}

    def is_target_used_as_proof(self, kind: ProofKind, target_id: str) -> bool:
        """Return True if any proof references (kind, target_id)."""
        found = self._connection.scalar(
            select(claim_proofs_table.c.id)
            .where(claim_proofs_table.c.organization_id == self._organization_id)
            .where(claim_proofs_table.c.kind == kind)
            .where(claim_proofs_table.c.target_id == target_id)
            .limit(1)
        )
        return found is not None


def is_used_as_proof(
    connection: Connection,
    organization_id: str,
    kind: ProofKind,
    target_id: str,
) -> bool:
    """Return True if any claim proof references this paper or run."""
    return ClaimRepository(connection, organization_id).is_target_used_as_proof(kind, target_id)

"""Reads and writes the proofs of claims."""

from collections import defaultdict
from collections.abc import Collection
from datetime import datetime
from typing import Any

from sqlalchemy import Connection, Row, Select, delete, insert, select, update

from research_bridge_server.claims.models import Proof, ProofKind
from research_bridge_server.database.queries import is_one_of
from research_bridge_server.database.tables.claims import claim_proofs_table
from research_bridge_server.database.tables.project_papers import project_papers_table


class ProofRepository:
    """Proofs of one organization's claims."""

    def __init__(self, connection: Connection, organization_id: str) -> None:
        self._connection = connection
        self._organization_id = organization_id

    def of_claims(self, claim_ids: Collection[str]) -> dict[str, list[Row[tuple[Any, ...]]]]:
        """Return the proof rows of these claims, by claim ID, oldest first."""
        rows = self._connection.execute(
            select(claim_proofs_table)
            .where(claim_proofs_table.c.organization_id == self._organization_id)
            .where(is_one_of(claim_proofs_table.c.claim_id, claim_ids))
            .order_by(claim_proofs_table.c.created_at.asc(), claim_proofs_table.c.id.asc())
        )
        grouped: dict[str, list[Row[tuple[Any, ...]]]] = defaultdict(list)
        for row in rows:
            grouped[row.claim_id].append(row)
        return grouped

    def find_row(self, proof_id: str, *, lock: bool = False) -> Row[tuple[Any, ...]] | None:
        """Return one proof row, or None if missing."""
        query: Select[tuple[Any, ...]] = (
            select(claim_proofs_table)
            .where(claim_proofs_table.c.organization_id == self._organization_id)
            .where(claim_proofs_table.c.id == proof_id)
        )
        return self._connection.execute(query.with_for_update() if lock else query).first()

    def add(self, proof: Proof, created_by: str, at: datetime) -> None:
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

    def mark_checked(
        self, proof_id: str, value_when_linked: str | None, checked_at: datetime
    ) -> None:
        """Record that a person checked the current value of a proof."""
        self._connection.execute(
            update(claim_proofs_table)
            .where(claim_proofs_table.c.organization_id == self._organization_id)
            .where(claim_proofs_table.c.id == proof_id)
            .values(value_when_linked=value_when_linked, checked_at=checked_at)
        )

    def delete(self, proof_id: str) -> None:
        """Delete one proof row."""
        self._connection.execute(
            delete(claim_proofs_table)
            .where(claim_proofs_table.c.organization_id == self._organization_id)
            .where(claim_proofs_table.c.id == proof_id)
        )

    def retracted_papers(self, paper_ids: Collection[str]) -> set[str]:
        """Return which of these project papers are marked retracted."""
        return set(
            self._connection.scalars(
                select(project_papers_table.c.id)
                .where(project_papers_table.c.organization_id == self._organization_id)
                .where(is_one_of(project_papers_table.c.id, paper_ids))
                .where(project_papers_table.c.retracted)
            )
        )

    def is_used(self, kind: ProofKind, target_id: str) -> bool:
        """Return True if any claim uses this paper or run result as proof."""
        found = self._connection.scalar(
            select(claim_proofs_table.c.id)
            .where(claim_proofs_table.c.organization_id == self._organization_id)
            .where(claim_proofs_table.c.kind == kind)
            .where(claim_proofs_table.c.target_id == target_id)
            .limit(1)
        )
        return found is not None

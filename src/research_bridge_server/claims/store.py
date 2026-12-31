"""Reads and writes claims and proofs."""

from collections import defaultdict
from collections.abc import Sequence
from datetime import datetime
from typing import Any

from sqlalchemy import (
    Boolean,
    Column,
    Connection,
    DateTime,
    Integer,
    MetaData,
    Row,
    Select,
    Table,
    Text,
    delete,
    insert,
    select,
    update,
)

from research_bridge_server.claims.models import Proof, ProofKind

_metadata = MetaData()

_claims = Table(
    "claims",
    _metadata,
    Column("id", Text),
    Column("organization_id", Text),
    Column("project_id", Text),
    Column("text", Text),
    Column("question_id", Text),
    Column("state", Text),
    Column("version", Integer),
    Column("created_at", DateTime(timezone=True)),
    Column("created_by", Text),
    Column("suggested_by", Text),
)

_proofs = Table(
    "claim_proofs",
    _metadata,
    Column("id", Text),
    Column("organization_id", Text),
    Column("project_id", Text),
    Column("claim_id", Text),
    Column("kind", Text),
    Column("target_id", Text),
    Column("meaning", Text),
    Column("value_when_linked", Text),
    Column("quote", Text),
    Column("page", Text),
    Column("checked_at", DateTime(timezone=True)),
    Column("created_at", DateTime(timezone=True)),
    Column("created_by", Text),
)

_papers = Table(
    "project_papers",
    _metadata,
    Column("id", Text),
    Column("organization_id", Text),
    Column("project_id", Text),
    Column("retracted", Boolean),
)

_questions = Table(
    "questions",
    _metadata,
    Column("id", Text),
    Column("organization_id", Text),
    Column("project_id", Text),
)


class ClaimStore:
    """Repository of claims and proofs. It sees only one organization."""

    def __init__(self, connection: Connection, organization_id: str) -> None:
        self._connection = connection
        self._organization_id = organization_id

    def list_claim_rows(self, project_id: str) -> Sequence[Row[tuple[Any, ...]]]:
        """Return every claim row in a project, newest first."""
        return self._connection.execute(
            select(_claims)
            .where(_claims.c.organization_id == self._organization_id)
            .where(_claims.c.project_id == project_id)
            .order_by(_claims.c.created_at.desc(), _claims.c.id.desc())
        ).all()

    def find_claim_row(self, claim_id: str, *, lock: bool = False) -> Row[tuple[Any, ...]] | None:
        """Return one claim row, or None if missing."""
        query: Select[tuple[Any, ...]] = (
            select(_claims)
            .where(_claims.c.organization_id == self._organization_id)
            .where(_claims.c.id == claim_id)
        )
        return self._connection.execute(query.with_for_update() if lock else query).first()

    def add_claim(self, values: dict[str, object]) -> None:
        """Insert a new claim."""
        self._connection.execute(
            insert(_claims).values(organization_id=self._organization_id, **values)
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
            update(_claims)
            .where(_claims.c.organization_id == self._organization_id)
            .where(_claims.c.id == claim_id)
            .where(_claims.c.version == expected_version)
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
            select(_proofs)
            .where(_proofs.c.organization_id == self._organization_id)
            .where(_proofs.c.claim_id.in_(claim_ids))
            .order_by(_proofs.c.created_at.asc(), _proofs.c.id.asc())
        )
        grouped: dict[str, list[Row[tuple[Any, ...]]]] = defaultdict(list)
        for row in rows:
            grouped[row.claim_id].append(row)
        return grouped

    def find_proof_row(self, proof_id: str, *, lock: bool = False) -> Row[tuple[Any, ...]] | None:
        """Return one proof row, or None if missing."""
        query: Select[tuple[Any, ...]] = (
            select(_proofs)
            .where(_proofs.c.organization_id == self._organization_id)
            .where(_proofs.c.id == proof_id)
        )
        return self._connection.execute(query.with_for_update() if lock else query).first()

    def add_proof(self, proof: Proof, created_by: str, at: datetime) -> None:
        """Insert a new proof row."""
        self._connection.execute(
            insert(_proofs).values(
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
            update(_proofs)
            .where(_proofs.c.organization_id == self._organization_id)
            .where(_proofs.c.id == proof_id)
            .values(value_when_linked=value_when_linked, checked_at=checked_at)
        )

    def delete_proof(self, proof_id: str) -> None:
        """Delete one proof row."""
        self._connection.execute(
            delete(_proofs)
            .where(_proofs.c.organization_id == self._organization_id)
            .where(_proofs.c.id == proof_id)
        )

    def question_exists(self, project_id: str, question_id: str) -> bool:
        """Return True if the research question belongs to this project."""
        found = self._connection.scalar(
            select(_questions.c.id)
            .where(_questions.c.organization_id == self._organization_id)
            .where(_questions.c.project_id == project_id)
            .where(_questions.c.id == question_id)
        )
        return found is not None

    def paper_retraction_map(self, paper_ids: Sequence[str]) -> dict[str, bool]:
        """Return whether each project paper is marked retracted."""
        if not paper_ids:
            return {}
        rows = self._connection.execute(
            select(_papers.c.id, _papers.c.retracted)
            .where(_papers.c.organization_id == self._organization_id)
            .where(_papers.c.id.in_(paper_ids))
        )
        return {row.id: bool(row.retracted) for row in rows}

    def is_target_used_as_proof(self, kind: ProofKind, target_id: str) -> bool:
        """Return True if any proof references (kind, target_id)."""
        found = self._connection.scalar(
            select(_proofs.c.id)
            .where(_proofs.c.organization_id == self._organization_id)
            .where(_proofs.c.kind == kind)
            .where(_proofs.c.target_id == target_id)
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
    return ClaimStore(connection, organization_id).is_target_used_as_proof(kind, target_id)

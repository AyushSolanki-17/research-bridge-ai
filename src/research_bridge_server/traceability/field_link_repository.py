"""Reads the links that a record's own field makes, such as the question a claim answers.

They are read from the field, never copied into the links table, so the two cannot disagree.
"""

from datetime import datetime
from typing import Any

from sqlalchemy import (
    Column,
    ColumnElement,
    Connection,
    DateTime,
    Select,
    and_,
    cast,
    literal,
    null,
    or_,
    select,
    union_all,
)

from research_bridge_server.database.tables.claims import claim_proofs_table
from research_bridge_server.database.tables.claims import claims_table as claims
from research_bridge_server.database.tables.decisions import decisions_table as decisions
from research_bridge_server.database.tables.experiments import experiments_table as experiments
from research_bridge_server.database.tables.hypotheses import hypotheses_table as hypotheses
from research_bridge_server.database.tables.manuscripts import manuscript_section_claims_table
from research_bridge_server.database.tables.project_papers import project_papers_table as papers
from research_bridge_server.database.tables.runs import run_results_table, runs_table
from research_bridge_server.traceability.models import Link, RecordKind

type Query = Select[*tuple[Any, ...]]


class FieldLinkRepository:
    """Links made by fields in one organization. Their own ID is empty."""

    def __init__(self, connection: Connection, organization_id: str) -> None:
        self._connection = connection
        self._organization_id = organization_id

    def in_project(self, project_id: str) -> list[Link]:
        """Return every such link in a project."""
        return self._read(project_id)

    def of_record(self, project_id: str, kind: RecordKind, record_id: str) -> list[Link]:
        """Return such links that touch one record, from either side."""
        return self._read(project_id, (kind, record_id))

    def _read(self, project_id: str, node: tuple[RecordKind, str] | None = None) -> list[Link]:
        found = union_all(
            *(
                query.where(
                    query.selected_columns.organization_id == self._organization_id,
                    query.selected_columns.project_id == project_id,
                )
                for query in _QUERIES
            )
        ).subquery()
        query = select(found)
        if node is not None:
            kind, record_id = node
            query = query.where(
                or_(
                    and_(found.c.from_kind == kind.value, found.c.from_id == record_id),
                    and_(found.c.to_kind == kind.value, found.c.to_id == record_id),
                )
            )
        return [
            Link(
                id="",
                project_id=project_id,
                from_kind=RecordKind(row.from_kind),
                from_id=row.from_id,
                to_kind=RecordKind(row.to_kind),
                to_id=row.to_id,
                meaning=row.meaning,
                created_by=row.created_by,
                created_at=row.created_at,
            )
            for row in self._connection.execute(query)
        ]


def _link(
    source: tuple[RecordKind, Column[Any]],
    target: tuple[RecordKind, Column[Any]],
    *,
    at: ColumnElement[datetime],
    by: ColumnElement[str] | None = None,
    meaning: ColumnElement[str] | None = None,
) -> Query:
    """Read one kind of link: the record of `source` is named by the record of `target`."""
    table = target[1].table
    query = select(
        table.c.organization_id,
        table.c.project_id,
        literal(source[0].value).label("from_kind"),
        source[1].label("from_id"),
        literal(target[0].value).label("to_kind"),
        target[1].label("to_id"),
        (literal("") if meaning is None else meaning).label("meaning"),
        at.label("created_at"),
        (literal("") if by is None else by).label("created_by"),
    )
    return query.where(source[1].is_not(None))


_proofs = claim_proofs_table.c
_runs = runs_table.c
_placed = manuscript_section_claims_table.c

_QUERIES: tuple[Query, ...] = (
    _link(
        (RecordKind.QUESTION, hypotheses.c.question_id),
        (RecordKind.HYPOTHESIS, hypotheses.c.id),
        at=hypotheses.c.created_at,
        by=hypotheses.c.created_by,
    ),
    _link(
        (RecordKind.QUESTION, decisions.c.question_id),
        (RecordKind.DECISION, decisions.c.id),
        at=decisions.c.decided_on,
        by=decisions.c.decided_by,
    ),
    _link(
        (RecordKind.QUESTION, papers.c.question_id),
        (RecordKind.PAPER, papers.c.id),
        at=papers.c.added_at,
    ),
    _link(
        (RecordKind.QUESTION, claims.c.question_id),
        (RecordKind.CLAIM, claims.c.id),
        at=claims.c.created_at,
        by=claims.c.created_by,
    ),
    _link(
        (RecordKind.HYPOTHESIS, experiments.c.hypothesis_id),
        (RecordKind.EXPERIMENT, experiments.c.id),
        at=experiments.c.created_at,
        by=experiments.c.created_by,
    ),
    _link(
        (RecordKind.PAPER, _proofs.target_id),
        (RecordKind.CLAIM, _proofs.claim_id),
        at=_proofs.created_at,
        by=_proofs.created_by,
        meaning=_proofs.meaning,
    ).where(_proofs.kind == "paper"),
    # Nobody records when a claim was placed in a section.
    _link(
        (RecordKind.CLAIM, _placed.claim_id),
        (RecordKind.SECTION, _placed.section_id),
        at=cast(null(), DateTime(timezone=True)),
    ),
    _link(
        (RecordKind.EXPERIMENT, _runs.experiment_id),
        (RecordKind.RUN, _runs.id),
        at=_runs.created_at,
        by=_runs.created_by,
    ),
    _link(
        (RecordKind.TICKET, _runs.ticket_id),
        (RecordKind.RUN, _runs.id),
        at=_runs.created_at,
        by=_runs.created_by,
    ),
    _link(
        (RecordKind.RUN, run_results_table.c.run_id),
        (RecordKind.CLAIM, _proofs.claim_id),
        at=_proofs.created_at,
        by=_proofs.created_by,
        meaning=_proofs.meaning,
    )
    .join(
        run_results_table,
        and_(
            run_results_table.c.organization_id == _proofs.organization_id,
            run_results_table.c.id == _proofs.target_id,
        ),
    )
    .where(_proofs.kind == "run"),
)

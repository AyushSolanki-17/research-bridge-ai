"""Reads the title, state and project of any record that can be linked."""

from collections.abc import Collection
from dataclasses import dataclass

from sqlalchemy import Column, Connection, Table, func, literal, select

from research_bridge_server.database.queries import is_one_of
from research_bridge_server.database.tables.claims import claims_table
from research_bridge_server.database.tables.decisions import decisions_table
from research_bridge_server.database.tables.epics import epics_table
from research_bridge_server.database.tables.experiments import experiments_table
from research_bridge_server.database.tables.hypotheses import hypotheses_table
from research_bridge_server.database.tables.manuscripts import manuscript_sections_table
from research_bridge_server.database.tables.project_papers import project_papers_table
from research_bridge_server.database.tables.questions import questions_table
from research_bridge_server.database.tables.runs import runs_table
from research_bridge_server.database.tables.tickets import tickets_table
from research_bridge_server.traceability.models import RecordKind, RecordSummary


@dataclass(frozen=True, slots=True)
class _Source:
    """Where the records of one kind are, and which columns describe them."""

    table: Table
    title: Column[str]
    state: Column[str] | None = None


_SOURCES: dict[RecordKind, _Source] = {
    RecordKind.QUESTION: _Source(questions_table, questions_table.c.text, questions_table.c.state),
    RecordKind.HYPOTHESIS: _Source(
        hypotheses_table, hypotheses_table.c.text, hypotheses_table.c.state
    ),
    RecordKind.DECISION: _Source(decisions_table, decisions_table.c.text),
    RecordKind.PAPER: _Source(project_papers_table, project_papers_table.c.title),
    RecordKind.TICKET: _Source(tickets_table, tickets_table.c.title, tickets_table.c.state),
    RecordKind.EXPERIMENT: _Source(
        experiments_table, experiments_table.c.title, experiments_table.c.state
    ),
    RecordKind.CLAIM: _Source(claims_table, claims_table.c.text, claims_table.c.state),
    RecordKind.SECTION: _Source(
        manuscript_sections_table,
        manuscript_sections_table.c.name,
        manuscript_sections_table.c.state,
    ),
    RecordKind.EPIC: _Source(epics_table, epics_table.c.title),
    RecordKind.RUN: _Source(runs_table, runs_table.c.number, runs_table.c.state),
}


class RecordRepository:
    """Linkable records of one organization."""

    def __init__(self, connection: Connection, organization_id: str) -> None:
        self._connection = connection
        self._organization_id = organization_id

    def summaries(self, kind: RecordKind, record_ids: Collection[str]) -> dict[str, RecordSummary]:
        """Return the records of one kind that exist, by ID."""
        source = _SOURCES.get(kind)
        if source is None or not record_ids:
            return {}
        table = source.table
        # A paper without a title is shown by its DOI.
        title = (
            func.coalesce(source.title, table.c.doi) if kind is RecordKind.PAPER else source.title
        )
        rows = self._connection.execute(
            select(
                table.c.id,
                table.c.project_id,
                title.label("title"),
                (literal(None) if source.state is None else source.state).label("state"),
            )
            .where(table.c.organization_id == self._organization_id)
            .where(is_one_of(table.c.id, record_ids))
        )
        return {
            row.id: RecordSummary(
                id=row.id,
                project_id=row.project_id,
                title=str(row.title or ""),
                state=None if row.state is None else str(row.state),
            )
            for row in rows
        }

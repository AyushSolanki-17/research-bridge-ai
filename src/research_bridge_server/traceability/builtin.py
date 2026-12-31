"""Built-in record resolvers for questions, hypotheses, decisions, papers and tickets."""

from collections.abc import Sequence

from sqlalchemy import Connection, Table, select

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
from research_bridge_server.traceability.registry import RecordResolver, register_kind


def _make_resolver(
    table: Table,
    title_column: str,
    state_column: str | None = None,
    fallback_column: str | None = None,
) -> RecordResolver:
    def resolve(
        connection: Connection,
        organization_id: str,
        record_ids: Sequence[str],
    ) -> dict[str, RecordSummary]:
        columns = [table.c.id, table.c.project_id, table.c[title_column]]
        if state_column is not None:
            columns.append(table.c[state_column])
        if fallback_column is not None:
            columns.append(table.c[fallback_column])
        rows = connection.execute(
            select(*columns)
            .where(table.c.organization_id == organization_id)
            .where(table.c.id.in_(record_ids))
        )
        found: dict[str, RecordSummary] = {}
        for row in rows:
            mapping = row._mapping
            title = mapping[title_column]
            if title is None and fallback_column is not None:
                title = mapping[fallback_column]
            state = mapping[state_column] if state_column is not None else None
            found[mapping["id"]] = RecordSummary(
                id=mapping["id"],
                project_id=mapping["project_id"],
                title=str(title or ""),
                state=str(state) if state is not None else None,
            )
        return found

    return resolve


def register_builtin_kinds() -> None:
    """Register resolvers for the core record kinds already in the server."""
    register_kind(RecordKind.QUESTION, _make_resolver(questions_table, "text", "state"))
    register_kind(RecordKind.HYPOTHESIS, _make_resolver(hypotheses_table, "text", "state"))
    register_kind(RecordKind.DECISION, _make_resolver(decisions_table, "text"))
    register_kind(RecordKind.PAPER, _make_resolver(project_papers_table, "title", None, "doi"))
    register_kind(RecordKind.TICKET, _make_resolver(tickets_table, "title", "state"))
    register_kind(RecordKind.EXPERIMENT, _make_resolver(experiments_table, "title", "state"))
    register_kind(RecordKind.CLAIM, _make_resolver(claims_table, "text", "state"))
    register_kind(RecordKind.SECTION, _make_resolver(manuscript_sections_table, "name", "state"))
    register_kind(RecordKind.EPIC, _make_resolver(epics_table, "title"))
    register_kind(RecordKind.RUN, _make_resolver(runs_table, "number", "state"))

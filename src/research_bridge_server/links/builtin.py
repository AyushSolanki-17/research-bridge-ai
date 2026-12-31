"""Built-in record resolvers for questions, hypotheses, decisions, papers and tickets."""

from collections.abc import Sequence

from sqlalchemy import Column, Connection, MetaData, Table, Text, select

from research_bridge_server.links.models import RecordKind, RecordSummary
from research_bridge_server.links.registry import RecordResolver, register_kind

_metadata = MetaData()

_questions = Table(
    "questions",
    _metadata,
    Column("id", Text),
    Column("organization_id", Text),
    Column("project_id", Text),
    Column("text", Text),
    Column("state", Text),
)

_hypotheses = Table(
    "hypotheses",
    _metadata,
    Column("id", Text),
    Column("organization_id", Text),
    Column("project_id", Text),
    Column("text", Text),
    Column("state", Text),
)

_decisions = Table(
    "decisions",
    _metadata,
    Column("id", Text),
    Column("organization_id", Text),
    Column("project_id", Text),
    Column("text", Text),
)

_papers = Table(
    "project_papers",
    _metadata,
    Column("id", Text),
    Column("organization_id", Text),
    Column("project_id", Text),
    Column("title", Text),
    Column("doi", Text),
)

_tickets = Table(
    "tickets",
    _metadata,
    Column("id", Text),
    Column("organization_id", Text),
    Column("project_id", Text),
    Column("title", Text),
    Column("state", Text),
)

_experiments = Table(
    "experiments",
    _metadata,
    Column("id", Text),
    Column("organization_id", Text),
    Column("project_id", Text),
    Column("title", Text),
    Column("state", Text),
)

_claims = Table(
    "claims",
    _metadata,
    Column("id", Text),
    Column("organization_id", Text),
    Column("project_id", Text),
    Column("text", Text),
    Column("state", Text),
)

_sections = Table(
    "manuscript_sections",
    _metadata,
    Column("id", Text),
    Column("organization_id", Text),
    Column("project_id", Text),
    Column("name", Text),
    Column("state", Text),
)

_epics = Table(
    "epics",
    _metadata,
    Column("id", Text),
    Column("organization_id", Text),
    Column("project_id", Text),
    Column("title", Text),
)

_runs = Table(
    "run",
    _metadata,
    Column("id", Text),
    Column("organization_id", Text),
    Column("project_id", Text),
    Column("number", Text),
    Column("state", Text),
)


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
    register_kind(RecordKind.QUESTION, _make_resolver(_questions, "text", "state"))
    register_kind(RecordKind.HYPOTHESIS, _make_resolver(_hypotheses, "text", "state"))
    register_kind(RecordKind.DECISION, _make_resolver(_decisions, "text"))
    register_kind(RecordKind.PAPER, _make_resolver(_papers, "title", None, "doi"))
    register_kind(RecordKind.TICKET, _make_resolver(_tickets, "title", "state"))
    register_kind(RecordKind.EXPERIMENT, _make_resolver(_experiments, "title", "state"))
    register_kind(RecordKind.CLAIM, _make_resolver(_claims, "text", "state"))
    register_kind(RecordKind.SECTION, _make_resolver(_sections, "name", "state"))
    register_kind(RecordKind.EPIC, _make_resolver(_epics, "title"))
    register_kind(RecordKind.RUN, _make_resolver(_runs, "number", "state"))

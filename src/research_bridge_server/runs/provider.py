"""Provides run result values and provenance to claims."""

from sqlalchemy import Connection

from research_bridge_server.claims.models import RunResult
from research_bridge_server.runs.models import NumberSource
from research_bridge_server.runs.repository import RunRepository


class DatabaseResultProvider:
    """Looks up run results in PostgreSQL for claim proofs."""

    def __init__(self, connection: Connection) -> None:
        self._connection = connection

    def lookup(self, organization_id: str, project_id: str, target_id: str) -> RunResult | None:
        """Return the current result and provenance for target_id, or None."""
        store = RunRepository(self._connection, organization_id)
        row = store.find_result_with_run(project_id, target_id)
        if row is None:
            return None
        group_ids = store.valid_runs_in_group(project_id, row.experiment_id, row.ticket_id)
        file_count = store.count_files(row.run_id)
        return RunResult(
            value=row.value,
            source=row.source,
            code_committed=not bool(row.has_uncommitted_changes),
            run_count=len(group_ids) if group_ids else 1,
            reported_by_agent=row.source == NumberSource.REPORTED_BY_AGENT.value,
            results_file_attached=file_count > 0,
        )

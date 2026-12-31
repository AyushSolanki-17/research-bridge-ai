"""Provides run result values and provenance to claims."""

from sqlalchemy import Connection

from research_bridge_server.claims.models import RunResult
from research_bridge_server.runs.file_repository import FileRepository
from research_bridge_server.runs.models import NumberSource
from research_bridge_server.runs.repository import RunRepository
from research_bridge_server.runs.result_repository import ResultRepository


class DatabaseResultProvider:
    """Looks up run results in PostgreSQL for claim proofs."""

    def __init__(self, connection: Connection) -> None:
        self._connection = connection

    def lookup(self, organization_id: str, project_id: str, target_id: str) -> RunResult | None:
        """Return the current result and provenance for target_id, or None."""
        runs = RunRepository(self._connection, organization_id)
        results = ResultRepository(self._connection, organization_id)
        row = results.find_with_run(project_id, target_id)
        if row is None:
            return None
        group_ids = runs.valid_runs_in_group(project_id, row.experiment_id, row.ticket_id)
        file_count = FileRepository(self._connection, organization_id).count(row.run_id)
        return RunResult(
            value=row.value,
            source=row.source,
            code_committed=not bool(row.has_uncommitted_changes),
            run_count=len(group_ids) if group_ids else 1,
            reported_by_agent=row.source == NumberSource.REPORTED_BY_AGENT.value,
            results_file_attached=file_count > 0,
        )

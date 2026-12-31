"""Tells claims what run results say now, without claims knowing runs."""

from collections.abc import Collection, Mapping

from sqlalchemy import Connection

from research_bridge_server.claims.models import RunResult
from research_bridge_server.runs.file_repository import FileRepository
from research_bridge_server.runs.group_repository import GroupRepository
from research_bridge_server.runs.models import NumberSource
from research_bridge_server.runs.result_repository import ResultRepository


class DatabaseResultProvider:
    """Reads run results for claim proofs. It asks once for all of them."""

    def __init__(self, connection: Connection) -> None:
        self._connection = connection

    def current(
        self, organization_id: str, project_ids: Collection[str], target_ids: Collection[str]
    ) -> Mapping[str, RunResult]:
        """Return each result that exists in these projects, by its ID."""
        if not target_ids:
            return {}
        groups = GroupRepository(self._connection, organization_id)
        rows = ResultRepository(self._connection, organization_id).list_with_runs(
            project_ids, target_ids
        )
        # Runs repeat each other in the same experiment or, without one, for the same ticket.
        of_experiment = groups.count_valid_by(
            "experiment_id", {row.experiment_id for row in rows if row.experiment_id}
        )
        of_ticket = groups.count_valid_by(
            "ticket_id", {row.ticket_id for row in rows if row.ticket_id and not row.experiment_id}
        )
        with_files = FileRepository(self._connection, organization_id).runs_with_files(
            {row.run_id for row in rows}
        )
        return {
            row.id: RunResult(
                value=row.value,
                source=row.source,
                code_committed=not row.has_uncommitted_changes,
                run_count=(
                    of_experiment.get(row.experiment_id, 1)
                    if row.experiment_id
                    else of_ticket.get(row.ticket_id, 1)
                ),
                reported_by_agent=row.source == NumberSource.REPORTED_BY_AGENT.value,
                results_file_attached=row.run_id in with_files,
            )
            for row in rows
        }

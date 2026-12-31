"""Deletes projects for good, with every record that belongs to them."""

from datetime import datetime

from sqlalchemy import Connection, Table, delete, select

from research_bridge_server.database.final_records import final_records_unlocked
from research_bridge_server.database.queries import is_one_of
from research_bridge_server.database.tables.metadata import metadata
from research_bridge_server.database.tables.projects import projects_table
from research_bridge_server.database.tables.runs import run_result_versions_table, run_results_table
from research_bridge_server.projects.models import ProjectState


class PurgeRepository:
    """Works on every organization, because the server itself cleans up."""

    def __init__(self, connection: Connection) -> None:
        self._connection = connection

    def list_deleted_before(self, moment: datetime) -> list[str]:
        """Return the IDs of the projects that were deleted at or before this moment."""
        return list(
            self._connection.scalars(
                select(projects_table.c.id)
                .where(projects_table.c.state == ProjectState.DELETED)
                .where(projects_table.c.deleted_at <= moment)
            )
        )

    def delete_for_good(self, project_ids: list[str]) -> None:
        """Delete these projects and all their records."""
        with final_records_unlocked(self._connection):
            results = select(run_results_table.c.id).where(
                is_one_of(run_results_table.c.project_id, project_ids)
            )
            self._connection.execute(
                delete(run_result_versions_table).where(
                    run_result_versions_table.c.result_id.in_(results)
                )
            )
            for table in tables_of_projects():
                self._connection.execute(
                    delete(table).where(is_one_of(table.c.project_id, project_ids))
                )
            self._connection.execute(
                delete(projects_table).where(is_one_of(projects_table.c.id, project_ids))
            )


def tables_of_projects() -> list[Table]:
    """Return every table whose rows belong to a project, children before their parents."""
    return [table for table in reversed(metadata.sorted_tables) if "project_id" in table.c]

"""Reads and writes what is known about the files of runs."""

from collections import defaultdict
from collections.abc import Collection, Mapping, Sequence
from typing import Any
from uuid import uuid4

from sqlalchemy import Connection, Row, select
from sqlalchemy.dialects.postgresql import insert as pg_insert

from research_bridge_server.database.queries import is_one_of
from research_bridge_server.database.tables.runs import run_files_table


class FileRepository:
    """Files of one organization's runs. The files themselves are kept elsewhere."""

    def __init__(self, connection: Connection, organization_id: str) -> None:
        self._connection = connection
        self._organization_id = organization_id

    def add_all(self, rows: Sequence[Mapping[str, Any]]) -> None:
        """Save files. One that the run already has, with the same content, is left alone."""
        if rows:
            own = [
                {"id": str(uuid4()), "organization_id": self._organization_id, **row}
                for row in rows
            ]
            self._connection.execute(
                pg_insert(run_files_table).on_conflict_do_nothing(
                    constraint="run_file_run_id_name_sha256_key"
                ),
                own,
            )

    def of_runs(self, run_ids: Collection[str]) -> dict[str, list[Row[tuple[Any, ...]]]]:
        """Return file rows grouped by run_id."""
        rows = self._connection.execute(
            select(run_files_table)
            .where(run_files_table.c.organization_id == self._organization_id)
            .where(is_one_of(run_files_table.c.run_id, run_ids))
            .order_by(run_files_table.c.created_at.asc(), run_files_table.c.name.asc())
        )
        grouped: dict[str, list[Row[tuple[Any, ...]]]] = defaultdict(list)
        for row in rows:
            grouped[row.run_id].append(row)
        return grouped

    def runs_with_files(self, run_ids: Collection[str]) -> set[str]:
        """Return which of these runs have at least one file."""
        return set(
            self._connection.scalars(
                select(run_files_table.c.run_id)
                .distinct()
                .where(run_files_table.c.organization_id == self._organization_id)
                .where(is_one_of(run_files_table.c.run_id, run_ids))
            )
        )

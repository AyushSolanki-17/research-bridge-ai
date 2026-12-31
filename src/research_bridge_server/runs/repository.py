"""Reads and writes runs, events, results, result versions, and files."""

from collections import defaultdict
from collections.abc import Sequence
from datetime import datetime
from typing import Any

from sqlalchemy import (
    Connection,
    Row,
    Select,
    case,
    func,
    insert,
    select,
    update,
)
from sqlalchemy.dialects.postgresql import insert as pg_insert

from research_bridge_server.database.tables.experiments import experiments_table
from research_bridge_server.database.tables.runs import (
    run_events_table,
    run_files_table,
    run_result_versions_table,
    run_results_table,
    runs_table,
)
from research_bridge_server.database.tables.tickets import tickets_table


class RunRepository:
    """Repository of runs. It sees only one organization."""

    def __init__(self, connection: Connection, organization_id: str) -> None:
        self._connection = connection
        self._organization_id = organization_id

    def next_number(self, project_id: str) -> int:
        """Return the next sequential run number for a project."""
        current = self._connection.scalar(
            select(func.coalesce(func.max(runs_table.c.number), 0))
            .where(runs_table.c.organization_id == self._organization_id)
            .where(runs_table.c.project_id == project_id)
        )
        return int(current or 0) + 1

    def ticket_exists(self, project_id: str, ticket_id: str) -> bool:
        """Return True if the ticket belongs to this project and organization."""
        found = self._connection.scalar(
            select(tickets_table.c.id)
            .where(tickets_table.c.organization_id == self._organization_id)
            .where(tickets_table.c.project_id == project_id)
            .where(tickets_table.c.id == ticket_id)
        )
        return found is not None

    def experiment_exists(self, project_id: str, experiment_id: str) -> bool:
        """Return True if the experiment belongs to this project and organization."""
        found = self._connection.scalar(
            select(experiments_table.c.id)
            .where(experiments_table.c.organization_id == self._organization_id)
            .where(experiments_table.c.project_id == project_id)
            .where(experiments_table.c.id == experiment_id)
        )
        return found is not None

    def add_run(self, values: dict[str, Any]) -> None:
        """Insert a new run row."""
        self._connection.execute(
            insert(runs_table).values(organization_id=self._organization_id, **values)
        )

    def find_run_row(self, run_id: str, *, lock: bool = False) -> Row[tuple[Any, ...]] | None:
        """Return one run row, or None if missing."""
        query: Select[tuple[Any, ...]] = (
            select(runs_table)
            .where(runs_table.c.organization_id == self._organization_id)
            .where(runs_table.c.id == run_id)
        )
        return self._connection.execute(query.with_for_update() if lock else query).first()

    def list_run_rows(
        self,
        project_id: str,
        *,
        experiment_id: str | None = None,
        ticket_id: str | None = None,
    ) -> Sequence[Row[tuple[Any, ...]]]:
        """Return run rows for a project, newest number first."""
        query = (
            select(runs_table)
            .where(runs_table.c.organization_id == self._organization_id)
            .where(runs_table.c.project_id == project_id)
        )
        if experiment_id is not None:
            query = query.where(runs_table.c.experiment_id == experiment_id)
        if ticket_id is not None:
            query = query.where(runs_table.c.ticket_id == ticket_id)
        return self._connection.execute(query.order_by(runs_table.c.number.desc())).all()

    def list_run_rows_by_ids(
        self, project_id: str, run_ids: Sequence[str]
    ) -> Sequence[Row[tuple[Any, ...]]]:
        """Return run rows matching the given IDs within a project."""
        if not run_ids:
            return []
        return self._connection.execute(
            select(runs_table)
            .where(runs_table.c.organization_id == self._organization_id)
            .where(runs_table.c.project_id == project_id)
            .where(runs_table.c.id.in_(run_ids))
            .order_by(runs_table.c.number.asc())
        ).all()

    def invalidate_run(self, run_id: str, reason: str, at: datetime) -> None:
        """Mark a run as not_valid with a reason."""
        self._connection.execute(
            update(runs_table)
            .where(runs_table.c.organization_id == self._organization_id)
            .where(runs_table.c.id == run_id)
            .values(state="not_valid", invalidated_reason=reason, invalidated_at=at)
        )

    def update_run_signal(
        self,
        run_id: str,
        *,
        last_signal_at: datetime,
        state: str | None = None,
        ended_at: datetime | None = None,
    ) -> None:
        """Advance last_signal_at (never backwards) and update state unless not_valid."""
        values: dict[str, Any] = {
            "last_signal_at": func.greatest(runs_table.c.last_signal_at, last_signal_at)
        }
        if state is not None:
            values["state"] = case(
                (runs_table.c.state == "not_valid", runs_table.c.state),
                else_=state,
            )
        if ended_at is not None:
            values["ended_at"] = case(
                (runs_table.c.state == "not_valid", runs_table.c.ended_at),
                else_=ended_at,
            )
        self._connection.execute(
            update(runs_table)
            .where(runs_table.c.organization_id == self._organization_id)
            .where(runs_table.c.id == run_id)
            .values(**values)
        )

    def valid_runs_in_group(
        self, project_id: str, experiment_id: str | None, ticket_id: str | None
    ) -> list[str]:
        """Return IDs of non-invalid runs in the same experiment (or ticket if no experiment)."""
        query = (
            select(runs_table.c.id)
            .where(runs_table.c.organization_id == self._organization_id)
            .where(runs_table.c.project_id == project_id)
            .where(runs_table.c.state != "not_valid")
        )
        if experiment_id is not None:
            query = query.where(runs_table.c.experiment_id == experiment_id)
        elif ticket_id is not None:
            query = query.where(runs_table.c.ticket_id == ticket_id)
        else:
            return []
        return [str(row[0]) for row in self._connection.execute(query).all()]

    def result_rows_for_runs(self, run_ids: Sequence[str]) -> dict[str, list[Row[tuple[Any, ...]]]]:
        """Return run_result rows grouped by run_id."""
        if not run_ids:
            return {}
        rows = self._connection.execute(
            select(run_results_table)
            .where(run_results_table.c.organization_id == self._organization_id)
            .where(run_results_table.c.run_id.in_(run_ids))
            .order_by(run_results_table.c.name.asc())
        )
        grouped: dict[str, list[Row[tuple[Any, ...]]]] = defaultdict(list)
        for row in rows:
            grouped[row.run_id].append(row)
        return grouped

    def result_values_by_name(self, run_ids: Sequence[str]) -> dict[str, list[str]]:
        """Return result values grouped by metric name across the given runs."""
        if not run_ids:
            return {}
        rows = self._connection.execute(
            select(run_results_table.c.name, run_results_table.c.value)
            .where(run_results_table.c.organization_id == self._organization_id)
            .where(run_results_table.c.run_id.in_(run_ids))
        )
        grouped: dict[str, list[str]] = defaultdict(list)
        for row in rows:
            grouped[row.name].append(row.value)
        return grouped

    def find_result_row(
        self, run_id: str, result_name_or_id: str, *, lock: bool = False
    ) -> Row[tuple[Any, ...]] | None:
        """Find a result within a run by either its name or its ID."""
        query: Select[tuple[Any, ...]] = (
            select(run_results_table)
            .where(run_results_table.c.organization_id == self._organization_id)
            .where(run_results_table.c.run_id == run_id)
            .where(
                (run_results_table.c.name == result_name_or_id)
                | (run_results_table.c.id == result_name_or_id)
            )
        )
        return self._connection.execute(query.with_for_update() if lock else query).first()

    def find_result_with_run(
        self, project_id: str, result_id: str
    ) -> Row[Any, Any, Any, Any, Any, Any, Any, Any] | None:
        """Return a run result joined with its run for ResultProvider lookups."""
        return self._connection.execute(
            select(
                run_results_table.c.id,
                run_results_table.c.run_id,
                run_results_table.c.name,
                run_results_table.c.value,
                run_results_table.c.source,
                runs_table.c.has_uncommitted_changes,
                runs_table.c.experiment_id,
                runs_table.c.ticket_id,
            )
            .join(
                runs_table,
                (runs_table.c.id == run_results_table.c.run_id)
                & (runs_table.c.organization_id == run_results_table.c.organization_id),
            )
            .where(run_results_table.c.organization_id == self._organization_id)
            .where(run_results_table.c.project_id == project_id)
            .where(run_results_table.c.id == result_id)
        ).first()

    def add_result_with_version(
        self,
        result_values: dict[str, Any],
        version_values: dict[str, Any],
    ) -> None:
        """Insert a run result and its initial version."""
        self._connection.execute(
            insert(run_results_table).values(organization_id=self._organization_id, **result_values)
        )
        self._connection.execute(
            insert(run_result_versions_table).values(
                organization_id=self._organization_id, **version_values
            )
        )

    def add_result_version(
        self,
        *,
        result_id: str,
        version_id: str,
        value: str,
        source: str,
        reason: str,
        at: datetime,
    ) -> None:
        """Append a new version to an existing result and point the result at it."""
        current_max = self._connection.scalar(
            select(func.coalesce(func.max(run_result_versions_table.c.version_number), 0))
            .where(run_result_versions_table.c.organization_id == self._organization_id)
            .where(run_result_versions_table.c.result_id == result_id)
        )
        next_ver = int(current_max or 0) + 1
        self._connection.execute(
            insert(run_result_versions_table).values(
                id=version_id,
                organization_id=self._organization_id,
                result_id=result_id,
                version_number=next_ver,
                value=value,
                source=source,
                reason=reason,
                at=at,
            )
        )
        self._connection.execute(
            update(run_results_table)
            .where(run_results_table.c.organization_id == self._organization_id)
            .where(run_results_table.c.id == result_id)
            .values(value=value, source=source, updated_at=at)
        )

    def versions_for_results(
        self, result_ids: Sequence[str]
    ) -> dict[str, list[Row[tuple[Any, ...]]]]:
        """Return version rows grouped by result_id in chronological order."""
        if not result_ids:
            return {}
        rows = self._connection.execute(
            select(run_result_versions_table)
            .where(run_result_versions_table.c.organization_id == self._organization_id)
            .where(run_result_versions_table.c.result_id.in_(result_ids))
            .order_by(run_result_versions_table.c.version_number.asc())
        )
        grouped: dict[str, list[Row[tuple[Any, ...]]]] = defaultdict(list)
        for row in rows:
            grouped[row.result_id].append(row)
        return grouped

    def add_file(self, values: dict[str, Any]) -> bool:
        """Insert a run_file row, ignoring exact duplicates of (run_id, name, sha256)."""
        statement = (
            pg_insert(run_files_table)
            .values(organization_id=self._organization_id, **values)
            .on_conflict_do_nothing(constraint="run_file_run_id_name_sha256_key")
            .returning(run_files_table.c.id)
        )
        return self._connection.scalar(statement) is not None

    def files_for_runs(self, run_ids: Sequence[str]) -> dict[str, list[Row[tuple[Any, ...]]]]:
        """Return file rows grouped by run_id."""
        if not run_ids:
            return {}
        rows = self._connection.execute(
            select(run_files_table)
            .where(run_files_table.c.organization_id == self._organization_id)
            .where(run_files_table.c.run_id.in_(run_ids))
            .order_by(run_files_table.c.created_at.asc(), run_files_table.c.name.asc())
        )
        grouped: dict[str, list[Row[tuple[Any, ...]]]] = defaultdict(list)
        for row in rows:
            grouped[row.run_id].append(row)
        return grouped

    def count_files(self, run_id: str) -> int:
        """Return how many files are attached to a run."""
        count = self._connection.scalar(
            select(func.count(run_files_table.c.id))
            .where(run_files_table.c.organization_id == self._organization_id)
            .where(run_files_table.c.run_id == run_id)
        )
        return int(count or 0)

    def insert_event_if_new(self, values: dict[str, Any]) -> bool:
        """Insert one event. Returns False if (run_id, number) already exists."""
        statement = (
            pg_insert(run_events_table)
            .values(organization_id=self._organization_id, **values)
            .on_conflict_do_nothing(index_elements=["run_id", "number"])
            .returning(run_events_table.c.id)
        )
        return self._connection.scalar(statement) is not None

    def list_events(
        self,
        run_id: str,
        *,
        after: int | None = None,
        kind: str | None = None,
        limit: int = 1000,
    ) -> Sequence[Row[tuple[Any, ...]]]:
        """Return events for a run in number order."""
        query = (
            select(run_events_table)
            .where(run_events_table.c.organization_id == self._organization_id)
            .where(run_events_table.c.run_id == run_id)
        )
        if after is not None:
            query = query.where(run_events_table.c.number > after)
        if kind is not None:
            query = query.where(run_events_table.c.kind == kind)
        return self._connection.execute(
            query.order_by(run_events_table.c.number.asc()).limit(limit)
        ).all()

    def series_events(self, run_id: str, name: str) -> Sequence[Row[Any, Any, Any, Any]]:
        """Return numeric events for one metric name ordered by step and number."""
        return self._connection.execute(
            select(
                run_events_table.c.number,
                run_events_table.c.step,
                run_events_table.c.value,
                run_events_table.c.at,
            )
            .where(run_events_table.c.organization_id == self._organization_id)
            .where(run_events_table.c.run_id == run_id)
            .where(run_events_table.c.kind == "metric")
            .where(run_events_table.c.name == name)
            .where(run_events_table.c.value.is_not(None))
            .order_by(run_events_table.c.step.asc().nulls_last(), run_events_table.c.number.asc())
        ).all()

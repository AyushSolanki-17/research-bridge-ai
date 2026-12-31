"""Reads and writes the results of runs, with every earlier version."""

from collections import defaultdict
from collections.abc import Collection, Sequence
from datetime import datetime
from typing import Any
from uuid import uuid4

from sqlalchemy import Connection, Row, Select, func, insert, select, update

from research_bridge_server.database.queries import is_one_of
from research_bridge_server.database.tables.runs import (
    run_result_versions_table,
    run_results_table,
    runs_table,
)
from research_bridge_server.runs.models import NewResult, NumberSource


class ResultRepository:
    """Results of one organization's runs. A value is never overwritten: it gets a new version."""

    def __init__(self, connection: Connection, organization_id: str) -> None:
        self._connection = connection
        self._organization_id = organization_id

    def add_all(self, results: Sequence[NewResult]) -> None:
        """Save new results, each with its first version."""
        if not results:
            return
        ids = [str(uuid4()) for _ in results]
        self._connection.execute(
            insert(run_results_table),
            [self._result_row(key, result) for key, result in zip(ids, results, strict=True)],
        )
        self._connection.execute(
            insert(run_result_versions_table),
            [self._first_version(key, result) for key, result in zip(ids, results, strict=True)],
        )

    def of_runs(self, run_ids: Collection[str]) -> dict[str, list[Row[tuple[Any, ...]]]]:
        """Return run_result rows grouped by run_id."""
        rows = self._connection.execute(
            select(run_results_table)
            .where(run_results_table.c.organization_id == self._organization_id)
            .where(is_one_of(run_results_table.c.run_id, run_ids))
            .order_by(run_results_table.c.name.asc())
        )
        grouped: dict[str, list[Row[tuple[Any, ...]]]] = defaultdict(list)
        for row in rows:
            grouped[row.run_id].append(row)
        return grouped

    def values_by_name(self, run_ids: Collection[str]) -> dict[str, list[str]]:
        """Return result values grouped by metric name across the given runs."""
        rows = self._connection.execute(
            select(run_results_table.c.name, run_results_table.c.value)
            .where(run_results_table.c.organization_id == self._organization_id)
            .where(is_one_of(run_results_table.c.run_id, run_ids))
        )
        grouped: dict[str, list[str]] = defaultdict(list)
        for row in rows:
            grouped[row.name].append(row.value)
        return grouped

    def find(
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

    def list_with_runs(
        self, project_ids: Collection[str], result_ids: Collection[str]
    ) -> Sequence[Row[Any, Any, Any, Any, Any, Any, Any]]:
        """Return these results of these projects, each with what its run says about it."""
        return self._connection.execute(
            select(
                run_results_table.c.id,
                run_results_table.c.run_id,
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
            .where(is_one_of(run_results_table.c.project_id, project_ids))
            .where(is_one_of(run_results_table.c.id, result_ids))
        ).all()

    def add_version(
        self,
        *,
        result_id: str,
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
                id=str(uuid4()),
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

    def versions_of(self, result_ids: Collection[str]) -> dict[str, list[Row[tuple[Any, ...]]]]:
        """Return version rows grouped by result_id in chronological order."""
        rows = self._connection.execute(
            select(run_result_versions_table)
            .where(run_result_versions_table.c.organization_id == self._organization_id)
            .where(is_one_of(run_result_versions_table.c.result_id, result_ids))
            .order_by(run_result_versions_table.c.version_number.asc())
        )
        grouped: dict[str, list[Row[tuple[Any, ...]]]] = defaultdict(list)
        for row in rows:
            grouped[row.result_id].append(row)
        return grouped

    def first_sent_value(self, result_id: str) -> str | None:
        """Return the oldest value that did not come from a recount."""
        found: str | None = self._connection.scalar(
            select(run_result_versions_table.c.value)
            .where(run_result_versions_table.c.organization_id == self._organization_id)
            .where(run_result_versions_table.c.result_id == result_id)
            .where(run_result_versions_table.c.source != NumberSource.COUNTED_AGAIN.value)
            .order_by(run_result_versions_table.c.version_number.asc())
            .limit(1)
        )
        return found

    def names_of(self, run_id: str) -> Sequence[str]:
        """Return the names of a run's results."""
        return self._connection.scalars(
            select(run_results_table.c.name)
            .where(run_results_table.c.organization_id == self._organization_id)
            .where(run_results_table.c.run_id == run_id)
            .order_by(run_results_table.c.name.asc())
        ).all()

    def _result_row(self, result_id: str, new: NewResult) -> dict[str, Any]:
        return {
            "id": result_id,
            "organization_id": self._organization_id,
            "project_id": new.project_id,
            "run_id": new.run_id,
            "name": new.name,
            "value": new.value,
            "unit": new.unit,
            "source": new.source.value,
            "correct_count": new.correct_count,
            "total_count": new.total_count,
            "updated_at": new.at,
        }

    def _first_version(self, result_id: str, new: NewResult) -> dict[str, Any]:
        return {
            "id": str(uuid4()),
            "organization_id": self._organization_id,
            "result_id": result_id,
            "version_number": 1,
            "value": new.value,
            "source": new.source.value,
            "reason": new.reason,
            "at": new.at,
        }

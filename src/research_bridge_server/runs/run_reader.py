"""Puts stored runs together with their results, versions, files and warnings."""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from sqlalchemy import Connection, Row

from research_bridge_server.runs.file_repository import FileRepository
from research_bridge_server.runs.group_repository import GroupRepository
from research_bridge_server.runs.models import (
    NumberSource,
    ResultVersion,
    Run,
    RunFile,
    RunResultRecord,
    RunState,
    compute_warnings,
    effective_state,
)
from research_bridge_server.runs.result_repository import ResultRepository
from research_bridge_server.runs.statistics import compute_result_range

type _Row = Row[tuple[Any, ...]]
type _GroupKey = tuple[str, str | None, str | None]


class RunReader:
    """Reads any number of runs with a few queries, plus two for each group they belong to."""

    def __init__(self, connection: Connection, organization_id: str, now: datetime) -> None:
        self._groups = GroupRepository(connection, organization_id)
        self._results = ResultRepository(connection, organization_id)
        self._files = FileRepository(connection, organization_id)
        self._now = now

    def read(self, rows: Sequence[_Row]) -> list[Run]:
        """Return these stored runs in full, in the same order."""
        run_ids = [row.id for row in rows]
        results = self._results.of_runs(run_ids)
        result_ids = [item.id for items in results.values() for item in items]
        versions = self._results.versions_of(result_ids)
        files = self._files.of_runs(run_ids)
        groups = {key: self._read_group(key) for key in {_group_of(row) for row in rows}}
        runs: list[Run] = []
        for row in rows:
            group = groups[_group_of(row)]
            own_results = [_to_result(item, versions, group) for item in results.get(row.id, [])]
            own_files = tuple(_to_file(item) for item in files.get(row.id, []))
            runs.append(self._to_run(row, group, own_results, own_files))
        return runs

    def _read_group(self, key: _GroupKey) -> "_Group":
        run_ids = self._groups.valid_runs(*key)
        return _Group(len(run_ids), self._results.values_by_name(run_ids))

    def _to_run(
        self, row: _Row, group: "_Group", results: list[RunResultRecord], files: tuple[RunFile, ...]
    ) -> Run:
        state = effective_state(RunState(row.state), row.last_signal_at, self._now)
        return Run(
            id=row.id,
            project_id=row.project_id,
            number=int(row.number),
            state=state,
            ticket=row.ticket_id,
            experiment=row.experiment_id,
            commit=row.commit,
            has_uncommitted_changes=bool(row.has_uncommitted_changes),
            changed_files=tuple(row.changed_files or ()),
            seed=row.seed,
            settings=dict(row.settings or {}),
            environment=dict(row.environment or {}),
            computer=row.computer,
            started_at=row.started_at,
            ended_at=row.ended_at,
            last_signal_at=row.last_signal_at,
            results=tuple(results),
            files=files,
            warnings=compute_warnings(
                commit=row.commit,
                has_uncommitted_changes=bool(row.has_uncommitted_changes),
                seed=row.seed,
                group_run_count=group.run_count,
                state=state,
            ),
            sent_by=NumberSource(row.sent_by),
            invalidated_reason=row.invalidated_reason,
            recount=dict(row.recount) if isinstance(row.recount, dict) else None,
        )


@dataclass(frozen=True, slots=True)
class _Group:
    """The valid runs that a run is compared with."""

    run_count: int
    values: dict[str, list[str]]


def _group_of(row: _Row) -> _GroupKey:
    """Runs of one experiment belong together. Without an experiment, those of one ticket do."""
    if row.experiment_id is not None:
        return (row.project_id, row.experiment_id, None)
    return (row.project_id, None, row.ticket_id)


def _to_result(row: _Row, versions: dict[str, list[_Row]], group: _Group) -> RunResultRecord:
    values = group.values.get(row.name, [row.value])
    return RunResultRecord(
        id=row.id,
        name=row.name,
        value=row.value,
        unit=row.unit,
        source=NumberSource(row.source),
        versions=tuple(
            ResultVersion(version.value, NumberSource(version.source), version.reason, version.at)
            for version in versions.get(row.id, [])
        ),
        range=compute_result_range(
            values, correct_count=row.correct_count, total_count=row.total_count
        ),
        run_count=len(values),
    )


def _to_file(row: _Row) -> RunFile:
    return RunFile(
        id=row.id,
        name=row.name,
        size=int(row.size),
        sha256=row.sha256,
        place=row.place,
        created_at=row.created_at,
    )

"""What a person can do with runs."""

import logging
from collections.abc import Collection, Sequence
from datetime import datetime
from typing import Any
from uuid import uuid4

from sqlalchemy import Connection, Row

from research_bridge_server.core.identity import Person
from research_bridge_server.projects.service import ProjectService
from research_bridge_server.runs.event_repository import EventRepository
from research_bridge_server.runs.exceptions import RunInvalid, RunNotFound, RunResultNotFound
from research_bridge_server.runs.file_repository import FileRepository
from research_bridge_server.runs.models import (
    NO_NEWS_AFTER,
    NewResult,
    NumberSource,
    Run,
    RunComparison,
    RunEvent,
    RunState,
    SeriesPoint,
)
from research_bridge_server.runs.new_run_rules import (
    CheckedResult,
    CheckedRun,
    check_new_run,
    check_result_value,
)
from research_bridge_server.runs.repository import RunRepository
from research_bridge_server.runs.result_repository import ResultRepository
from research_bridge_server.runs.run_reader import RunReader
from research_bridge_server.runs.schemas import CreateRunRequest
from research_bridge_server.runs.statistics import compute_comparison, downsample_series

logger = logging.getLogger(__name__)


class RunService:
    """Runs of the person's organization, inside one transaction."""

    def __init__(
        self,
        connection: Connection,
        person: Person,
        now: datetime,
        projects: ProjectService,
    ) -> None:
        organization_id = person.organization_id
        self._runs = RunRepository(connection, organization_id)
        self._events = EventRepository(connection, organization_id)
        self._results = ResultRepository(connection, organization_id)
        self._files = FileRepository(connection, organization_id)
        self._reader = RunReader(connection, organization_id, now)
        self._person = person
        self._now = now
        self._projects = projects

    def list_all(
        self,
        project_id: str,
        *,
        experiment_id: str | None = None,
        ticket_id: str | None = None,
        state: str | None = None,
    ) -> Sequence[Run]:
        """Return runs of a project filtered by experiment, ticket, and effective state."""
        self._projects.find(project_id)
        if state is not None and state not in {item.value for item in RunState}:
            raise RunInvalid(
                f"Unknown run state {state!r}. "
                "Use running, finished, failed, no_news, or not_valid."
            )
        rows = self._runs.list_all(
            project_id,
            experiment_id=experiment_id,
            ticket_id=ticket_id,
        )
        runs = self._reader.read(rows)
        if state is not None:
            runs = [run for run in runs if run.state.value == state]
        return runs

    def list_quiet(self, project_ids: Collection[str]) -> Sequence[Run]:
        """Return the running runs of these projects without news, the longest silent first."""
        return self._reader.read(self._runs.list_quiet(project_ids, self._now - NO_NEWS_AFTER))

    def invalid_numbers(self, run_ids: Sequence[str]) -> list[int]:
        """Return the numbers of those of these runs that a person marked as not valid."""
        return self._runs.invalid_numbers(run_ids)

    def import_fingerprints(self, project_id: str) -> set[str]:
        """Return what identifies the project's runs that came from table files."""
        return self._runs.import_fingerprints(project_id)

    def create(self, project_id: str, new: CreateRunRequest) -> Run:
        """Save a run typed by a person. Raises RunInvalid or ProjectNotFound."""
        return self.find(self.create_all(project_id, [check_new_run(new)])[0])

    def create_all(self, project_id: str, runs: Sequence[CheckedRun]) -> list[str]:
        """Save checked runs and return their IDs. Raises RunInvalid or ProjectNotFound."""
        self._projects.lock(project_id)
        for ticket_id in {run.ticket_id for run in runs if run.ticket_id}:
            if not self._runs.ticket_exists(project_id, ticket_id):
                raise RunInvalid("There is no such ticket in this project.")
        for experiment_id in {run.experiment_id for run in runs if run.experiment_id}:
            if not self._runs.experiment_exists(project_id, experiment_id):
                raise RunInvalid("There is no such experiment in this project.")

        first = self._runs.next_number(project_id)
        ids = [str(uuid4()) for _ in runs]
        same = {"project_id": project_id, "created_by": self._person.id}
        self._runs.add_all(
            [
                {**same, "id": key, "number": number, **run.to_row(self._now)}
                for number, (key, run) in enumerate(zip(ids, runs, strict=True), first)
            ]
        )
        self._results.add_all(
            [
                self._new_result(project_id, key, result)
                for key, run in zip(ids, runs, strict=True)
                for result in run.results
            ]
        )
        self._files.add_all(
            [
                {"project_id": project_id, "run_id": key, "created_at": self._now, **file}
                for key, run in zip(ids, runs, strict=True)
                for file in run.files
            ]
        )
        logger.info("runs created", extra={"count": len(ids), "project_id": project_id})
        return ids

    def _new_result(self, project_id: str, run_id: str, result: CheckedResult) -> NewResult:
        return NewResult(
            project_id=project_id,
            run_id=run_id,
            name=result.name,
            value=result.value,
            source=result.source,
            reason="Initial value",
            at=self._now,
            unit=result.unit,
            correct_count=result.correct_count,
            total_count=result.total_count,
        )

    def find(self, run_id: str) -> Run:
        """Return one run with its results, files, and computed warnings."""
        return self._reader.read([self._require(run_id)])[0]

    def list_events(
        self,
        run_id: str,
        *,
        after: int | None = None,
        kind: str | None = None,
    ) -> Sequence[RunEvent]:
        """Return ordered events for a run."""
        self._require(run_id)
        rows = self._events.list_all(run_id, after=after, kind=kind)
        return [
            RunEvent(
                id=row.id,
                run_id=row.run_id,
                number=row.number,
                kind=row.kind,
                name=row.name,
                step=row.step,
                value=row.value,
                payload=dict(row.payload or {}),
                at=row.at,
            )
            for row in rows
        ]

    def series(self, run_id: str, name: str) -> tuple[SeriesPoint, ...]:
        """Return at most 1,000 metric points, preserving first, last, lowest, and highest."""
        self._require(run_id)
        if not name.strip():
            raise RunInvalid("Include the metric name to fetch a series.")
        rows = self._events.list_metric(run_id, name.strip())
        points = [
            SeriesPoint(
                number=row.number,
                step=row.step,
                value=float(row.value),
                at=row.at,
            )
            for row in rows
        ]
        return downsample_series(points)

    def correct(
        self, run_id: str, result_name_or_id: str, value: str | int | float, reason: str
    ) -> Run:
        """Add a new version to a result without overwriting its previous value."""
        clean_reason = reason.strip()
        if not clean_reason:
            raise RunInvalid("A correction needs a reason.")
        self._require(run_id, lock=True)
        result_row = self._results.find(run_id, result_name_or_id, lock=True)
        if result_row is None:
            raise RunResultNotFound("There is no such result on this run.")
        self._results.add_version(
            result_id=result_row.id,
            value=check_result_value(value),
            source=NumberSource.TYPED_BY_PERSON.value,
            reason=clean_reason,
            at=self._now,
        )
        logger.info("run result corrected", extra={"run_id": run_id, "result_id": result_row.id})
        return self.find(run_id)

    def invalidate(self, run_id: str, reason: str) -> Run:
        """Mark a run as not_valid with a reason."""
        clean_reason = reason.strip()
        if not clean_reason:
            raise RunInvalid("Marking a run as not valid needs a reason.")
        self._require(run_id, lock=True)
        self._runs.invalidate(run_id, clean_reason, self._now)
        logger.info("run invalidated", extra={"run_id": run_id})
        return self.find(run_id)

    def compare(self, project_id: str, run_ids: Sequence[str]) -> RunComparison:
        """Compare selected runs side by side. Excludes not_valid runs from averages."""
        self._projects.find(project_id)
        cleaned = [run_id.strip() for run_id in run_ids if run_id.strip()]
        if not cleaned:
            raise RunInvalid("Include at least one run ID to compare.")
        rows = self._runs.list_by_ids(project_id, cleaned)
        found_ids = {row.id for row in rows}
        missing = [run_id for run_id in cleaned if run_id not in found_ids]
        if missing:
            raise RunNotFound(f"Run not found in this project: {', '.join(missing)}.")
        runs = self._reader.read(rows)
        return compute_comparison(runs)

    def _require(self, run_id: str, *, lock: bool = False) -> Row[tuple[Any, ...]]:
        row = self._runs.find(run_id, lock=lock)
        if row is None:
            raise RunNotFound("There is no such run. It may be in another organization.")
        return row

"""What a person can do with runs."""

import logging
from collections.abc import Sequence
from datetime import datetime
from math import isfinite
from typing import Any
from uuid import uuid4

from sqlalchemy import Connection, Row

from research_bridge_server.core.identity import Person
from research_bridge_server.projects.service import ProjectService
from research_bridge_server.runs.exceptions import (
    RunInvalid,
    RunNotFound,
    RunResultNotFound,
)
from research_bridge_server.runs.models import (
    NumberSource,
    ResultVersion,
    Run,
    RunComparison,
    RunEvent,
    RunFile,
    RunResultRecord,
    RunState,
    SeriesPoint,
    compute_comparison,
    compute_result_range,
    compute_warnings,
    downsample_series,
    effective_state,
)
from research_bridge_server.runs.repository import RunRepository
from research_bridge_server.runs.schemas import NewRun

logger = logging.getLogger(__name__)

_ALLOWED_MANUAL_SOURCES = frozenset({NumberSource.TYPED_BY_PERSON, NumberSource.REPORTED_BY_AGENT})


def _validate_result_value(value: object) -> str:
    """Reject missing values and non-finite floats (NaN, Inf, -Inf)."""
    if value is None or isinstance(value, bool):
        raise RunInvalid("Every result needs a valid value.")
    if isinstance(value, float) and not isfinite(value):
        raise RunInvalid("Result value must be a finite number (not NaN or Inf).")
    text = str(value).strip()
    if not text:
        raise RunInvalid("Every result needs a valid value.")
    try:
        parsed = float(text)
    except ValueError:
        return text
    if not isfinite(parsed):
        raise RunInvalid("Result value must be a finite number (not NaN or Inf).")
    return text


class RunService:
    """Runs of the person's organization, inside one transaction."""

    def __init__(
        self,
        connection: Connection,
        person: Person,
        now: datetime,
        projects: ProjectService,
    ) -> None:
        self._store = RunRepository(connection, person.organization_id)
        self._organization_id = person.organization_id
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
        rows = self._store.list_run_rows(
            project_id,
            experiment_id=experiment_id,
            ticket_id=ticket_id,
        )
        runs = self._build_runs(rows)
        if state is not None:
            runs = [run for run in runs if run.state.value == state]
        return runs

    def list_quiet(self, project_id: str) -> Sequence[Run]:
        """Return the running runs without news. Only those are loaded in full."""
        self._projects.find(project_id)
        quiet = [
            row
            for row in self._store.list_run_rows(project_id)
            if effective_state(RunState(row.state), row.last_signal_at, self._now)
            is RunState.NO_NEWS
        ]
        return self._build_runs(quiet)

    def find(self, run_id: str) -> Run:
        """Return one run with its results, files, and computed warnings."""
        row = self._store.find_run_row(run_id)
        if row is None:
            raise RunNotFound("There is no such run. It may be in another organization.")
        return self._build_runs([row])[0]

    def create(self, project_id: str, new: NewRun) -> Run:
        """Create a run typed by a person."""
        self._projects.lock(project_id)
        ticket_id = new.get("ticket") or None
        experiment_id = new.get("experiment") or None
        if not ticket_id and not experiment_id:
            raise RunInvalid("A run needs a ticket, an experiment, or both.")
        if ticket_id is not None and not self._store.ticket_exists(project_id, ticket_id):
            raise RunInvalid("There is no such ticket in this project.")
        if experiment_id is not None and not self._store.experiment_exists(
            project_id, experiment_id
        ):
            raise RunInvalid("There is no such experiment in this project.")

        raw_state = new.get("state", RunState.FINISHED)
        state = RunState(raw_state)
        if state in (RunState.NO_NEWS, RunState.NOT_VALID):
            raise RunInvalid(f"A new run cannot start in state {state.value}.")

        sent_by = NumberSource(new.get("sent_by", NumberSource.TYPED_BY_PERSON))
        if sent_by not in _ALLOWED_MANUAL_SOURCES:
            raise RunInvalid(
                "A typed run may only use sent_by 'typed_by_person' or 'reported_by_agent'."
            )
        run_id = str(uuid4())
        number = self._store.next_number(project_id)
        ended_at = self._now if state in (RunState.FINISHED, RunState.FAILED) else None
        self._store.add_run(
            {
                "id": run_id,
                "project_id": project_id,
                "number": number,
                "state": state.value,
                "ticket_id": ticket_id,
                "experiment_id": experiment_id,
                "commit": new.get("commit"),
                "has_uncommitted_changes": bool(new.get("has_uncommitted_changes", False)),
                "changed_files": list(new.get("changed_files", [])),
                "seed": new.get("seed"),
                "settings": dict(new.get("settings", {})),
                "environment": dict(new.get("environment", {})),
                "computer": new.get("computer"),
                "sent_by": sent_by.value,
                "started_at": self._now,
                "ended_at": ended_at,
                "last_signal_at": self._now,
                "created_by": self._person.id,
                "created_at": self._now,
            }
        )

        self._add_initial_results(project_id, run_id, sent_by, new.get("results", []))
        self._add_initial_files(project_id, run_id, new.get("files", []))
        logger.info("run created", extra={"run_id": run_id, "project_id": project_id})
        return self.find(run_id)

    def _add_initial_results(
        self,
        project_id: str,
        run_id: str,
        default_source: NumberSource,
        items: Sequence[Any],
    ) -> None:
        seen_names: set[str] = set()
        for item in items:
            name = str(item.get("name", "")).strip()
            if not name:
                raise RunInvalid("Every result needs a name.")
            if name in seen_names:
                raise RunInvalid(f"Duplicate result name {name!r} in one run.")
            seen_names.add(name)
            if "value" not in item:
                raise RunInvalid(f"Result {name!r} needs a value.")
            value_text = _validate_result_value(item["value"])
            source = NumberSource(item.get("source", default_source))
            if source not in _ALLOWED_MANUAL_SOURCES:
                raise RunInvalid(
                    f"Result {name!r} may only use source 'typed_by_person' or 'reported_by_agent'."
                )
            result_id = str(uuid4())
            self._store.add_result_with_version(
                {
                    "id": result_id,
                    "project_id": project_id,
                    "run_id": run_id,
                    "name": name,
                    "value": value_text,
                    "unit": item.get("unit"),
                    "source": source.value,
                    "correct_count": item.get("correct_count"),
                    "total_count": item.get("total_count"),
                    "updated_at": self._now,
                },
                {
                    "id": str(uuid4()),
                    "result_id": result_id,
                    "version_number": 1,
                    "value": value_text,
                    "source": source.value,
                    "reason": "Initial value",
                    "at": self._now,
                },
            )

    def _add_initial_files(self, project_id: str, run_id: str, items: Sequence[Any]) -> None:
        for file_item in items:
            if int(file_item["size"]) < 0:
                raise RunInvalid(f"File {file_item['name']!r} cannot have a negative size.")
            self._store.add_file(
                {
                    "id": str(uuid4()),
                    "project_id": project_id,
                    "run_id": run_id,
                    "name": file_item["name"],
                    "size": file_item["size"],
                    "sha256": file_item["sha256"],
                    "place": file_item["place"],
                    "created_at": self._now,
                }
            )

    def list_events(
        self,
        run_id: str,
        *,
        after: int | None = None,
        kind: str | None = None,
    ) -> Sequence[RunEvent]:
        """Return ordered events for a run."""
        self.find(run_id)
        rows = self._store.list_events(run_id, after=after, kind=kind)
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
        self.find(run_id)
        if not name.strip():
            raise RunInvalid("Include the metric name to fetch a series.")
        rows = self._store.series_events(run_id, name.strip())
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
        self,
        run_id: str,
        result_name_or_id: str,
        value: str | int | float,
        reason: str,
        source: NumberSource = NumberSource.TYPED_BY_PERSON,
    ) -> Run:
        """Add a new version to a result without overwriting its previous value."""
        clean_reason = reason.strip()
        if not clean_reason:
            raise RunInvalid("A correction needs a reason.")
        row = self._store.find_run_row(run_id, lock=True)
        if row is None:
            raise RunNotFound("There is no such run. It may be in another organization.")
        result_row = self._store.find_result_row(run_id, result_name_or_id, lock=True)
        if result_row is None:
            raise RunResultNotFound("There is no such result on this run.")
        self._store.add_result_version(
            result_id=result_row.id,
            version_id=str(uuid4()),
            value=_validate_result_value(value),
            source=source.value,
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
        row = self._store.find_run_row(run_id, lock=True)
        if row is None:
            raise RunNotFound("There is no such run. It may be in another organization.")
        self._store.invalidate_run(run_id, clean_reason, self._now)
        logger.info("run invalidated", extra={"run_id": run_id})
        return self.find(run_id)

    def compare(self, project_id: str, run_ids: Sequence[str]) -> RunComparison:
        """Compare selected runs side by side. Excludes not_valid runs from averages."""
        self._projects.find(project_id)
        cleaned = [run_id.strip() for run_id in run_ids if run_id.strip()]
        if not cleaned:
            raise RunInvalid("Include at least one run ID to compare.")
        rows = self._store.list_run_rows_by_ids(project_id, cleaned)
        found_ids = {row.id for row in rows}
        missing = [run_id for run_id in cleaned if run_id not in found_ids]
        if missing:
            raise RunNotFound(f"Run not found in this project: {', '.join(missing)}.")
        runs = self._build_runs(rows)
        return compute_comparison(runs)

    def _build_runs(self, rows: Sequence[Row[tuple[Any, ...]]]) -> list[Run]:
        if not rows:
            return []
        run_ids = [row.id for row in rows]
        results_by_run = self._store.result_rows_for_runs(run_ids)
        all_result_ids = [res.id for result_list in results_by_run.values() for res in result_list]
        versions_by_result = self._store.versions_for_results(all_result_ids)
        files_by_run = self._store.files_for_runs(run_ids)

        group_cache: dict[tuple[str, str | None, str | None], list[str]] = {}
        group_values_cache: dict[tuple[str, str | None, str | None], dict[str, list[str]]] = {}

        built: list[Run] = []
        for row in rows:
            group_key = (row.project_id, row.experiment_id, row.ticket_id)
            # Group by experiment when present; otherwise by ticket.
            lookup_key = (
                (row.project_id, row.experiment_id, None)
                if row.experiment_id is not None
                else (row.project_id, None, row.ticket_id)
            )
            if lookup_key not in group_cache:
                valid_ids = self._store.valid_runs_in_group(
                    group_key[0], group_key[1], group_key[2]
                )
                group_cache[lookup_key] = valid_ids
                group_values_cache[lookup_key] = self._store.result_values_by_name(valid_ids)
            group_run_ids = group_cache[lookup_key]
            group_values = group_values_cache[lookup_key]

            state = effective_state(RunState(row.state), row.last_signal_at, self._now)
            warnings = compute_warnings(
                commit=row.commit,
                has_uncommitted_changes=bool(row.has_uncommitted_changes),
                seed=row.seed,
                group_run_count=len(group_run_ids),
                state=state,
            )

            run_results: list[RunResultRecord] = []
            for res in results_by_run.get(row.id, []):
                version_rows = versions_by_result.get(res.id, [])
                versions = tuple(
                    ResultVersion(
                        value=v.value,
                        source=NumberSource(v.source),
                        reason=v.reason,
                        at=v.at,
                    )
                    for v in version_rows
                )
                values_in_group = group_values.get(res.name, [res.value])
                result_range = compute_result_range(
                    values_in_group,
                    correct_count=res.correct_count,
                    total_count=res.total_count,
                )
                run_results.append(
                    RunResultRecord(
                        id=res.id,
                        name=res.name,
                        value=res.value,
                        unit=res.unit,
                        source=NumberSource(res.source),
                        versions=versions,
                        range=result_range,
                        run_count=len(values_in_group),
                    )
                )

            files = tuple(
                RunFile(
                    id=f.id,
                    name=f.name,
                    size=int(f.size),
                    sha256=f.sha256,
                    place=f.place,
                    created_at=f.created_at,
                )
                for f in files_by_run.get(row.id, [])
            )

            built.append(
                Run(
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
                    results=tuple(run_results),
                    files=files,
                    warnings=warnings,
                    sent_by=NumberSource(row.sent_by),
                    invalidated_reason=row.invalidated_reason,
                    recount=dict(row.recount) if isinstance(row.recount, dict) else None,
                )
            )
        return built

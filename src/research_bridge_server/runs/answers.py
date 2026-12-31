"""What run routes answer."""

from datetime import datetime
from typing import Any

from pydantic import BaseModel

from research_bridge_server.runs.models import (
    NumberSource,
    ResultRange,
    ResultVersion,
    Run,
    RunComparison,
    RunEvent,
    RunFile,
    RunResultRecord,
    RunState,
    RunWarning,
    SeriesPoint,
)


class ResultVersionAnswer(BaseModel):
    """One version of a run result."""

    value: str
    source: NumberSource
    reason: str | None
    at: datetime

    @classmethod
    def of(cls, version: ResultVersion) -> "ResultVersionAnswer":
        """Build the answer for one result version."""
        return cls(
            value=version.value,
            source=version.source,
            reason=version.reason,
            at=version.at,
        )


class ResultRangeAnswer(BaseModel):
    """Range or Wilson interval for a run result."""

    kind: str
    low: float
    high: float
    note: str

    @classmethod
    def of(cls, result_range: ResultRange) -> "ResultRangeAnswer":
        """Build the answer for a result range."""
        return cls(
            kind=result_range.kind,
            low=result_range.low,
            high=result_range.high,
            note=result_range.note,
        )


class RunResultAnswer(BaseModel):
    """A result of a run as returned by the API."""

    id: str
    name: str
    value: str
    unit: str | None
    source: NumberSource
    versions: list[ResultVersionAnswer]
    range: ResultRangeAnswer | None
    run_count: int

    @classmethod
    def of(cls, result: RunResultRecord) -> "RunResultAnswer":
        """Build the answer for a run result."""
        return cls(
            id=result.id,
            name=result.name,
            value=result.value,
            unit=result.unit,
            source=result.source,
            versions=[ResultVersionAnswer.of(v) for v in result.versions],
            range=ResultRangeAnswer.of(result.range) if result.range is not None else None,
            run_count=result.run_count,
        )


class RunFileAnswer(BaseModel):
    """File metadata attached to a run."""

    id: str
    name: str
    size: int
    sha256: str
    place: str
    created_at: datetime

    @classmethod
    def of(cls, item: RunFile) -> "RunFileAnswer":
        """Build the answer for a run file."""
        return cls(
            id=item.id,
            name=item.name,
            size=item.size,
            sha256=item.sha256,
            place=item.place,
            created_at=item.created_at,
        )


class RunAnswer(BaseModel):
    """A run as the web app shows it."""

    id: str
    number: int
    state: RunState
    ticket: str | None
    experiment: str | None
    commit: str | None
    has_uncommitted_changes: bool
    changed_files: list[str]
    seed: int | None
    settings: dict[str, Any]
    environment: dict[str, Any]
    computer: str | None
    started_at: datetime
    ended_at: datetime | None
    last_signal_at: datetime
    results: list[RunResultAnswer]
    files: list[RunFileAnswer]
    warnings: list[RunWarning]
    sent_by: NumberSource
    invalidated_reason: str | None = None
    recount: dict[str, Any] | None = None

    @classmethod
    def of(cls, run: Run) -> "RunAnswer":
        """Build the answer for a run."""
        return cls(
            id=run.id,
            number=run.number,
            state=run.state,
            ticket=run.ticket,
            experiment=run.experiment,
            commit=run.commit,
            has_uncommitted_changes=run.has_uncommitted_changes,
            changed_files=list(run.changed_files),
            seed=run.seed,
            settings=run.settings,
            environment=run.environment,
            computer=run.computer,
            started_at=run.started_at,
            ended_at=run.ended_at,
            last_signal_at=run.last_signal_at,
            results=[RunResultAnswer.of(r) for r in run.results],
            files=[RunFileAnswer.of(f) for f in run.files],
            warnings=list(run.warnings),
            sent_by=run.sent_by,
            invalidated_reason=run.invalidated_reason,
            recount=run.recount,
        )


class RunEventAnswer(BaseModel):
    """One event of a run."""

    id: str
    run_id: str
    number: int
    kind: str
    name: str | None
    step: int | None
    value: float | None
    payload: dict[str, Any]
    at: datetime

    @classmethod
    def of(cls, event: RunEvent) -> "RunEventAnswer":
        """Build the answer for a run event."""
        return cls(
            id=event.id,
            run_id=event.run_id,
            number=event.number,
            kind=event.kind,
            name=event.name,
            step=event.step,
            value=event.value,
            payload=event.payload,
            at=event.at,
        )


class SeriesPointAnswer(BaseModel):
    """One point in a downsampled metric series."""

    number: int
    step: int | None
    value: float
    at: datetime

    @classmethod
    def of(cls, point: SeriesPoint) -> "SeriesPointAnswer":
        """Build the answer for one series point."""
        return cls(number=point.number, step=point.step, value=point.value, at=point.at)


class ExcludedRunAnswer(BaseModel):
    """A not_valid run excluded from comparison averages."""

    id: str
    number: int
    state: RunState
    reason: str | None


class ComparedRunRowAnswer(BaseModel):
    """One row in a comparison answer."""

    id: str
    number: int
    state: RunState
    commit: str | None
    seed: int | None
    settings: dict[str, Any]
    results: dict[str, str | None]


class RunComparisonAnswer(BaseModel):
    """Side-by-side comparison of runs."""

    runs: list[ComparedRunRowAnswer]
    result_columns: list[str]
    differing_settings: dict[str, dict[str, Any]]
    averages: dict[str, float | None]
    excluded_runs: list[ExcludedRunAnswer]

    @classmethod
    def of(cls, comparison: RunComparison) -> "RunComparisonAnswer":
        """Build the answer for a run comparison."""
        return cls(
            runs=[
                ComparedRunRowAnswer(
                    id=row.id,
                    number=row.number,
                    state=row.state,
                    commit=row.commit,
                    seed=row.seed,
                    settings=row.settings,
                    results=row.results,
                )
                for row in comparison.runs
            ],
            result_columns=list(comparison.result_columns),
            differing_settings=comparison.differing_settings,
            averages=comparison.averages,
            excluded_runs=[
                ExcludedRunAnswer(
                    id=item.id,
                    number=item.number,
                    state=item.state,
                    reason=item.reason,
                )
                for item in comparison.excluded_runs
            ],
        )

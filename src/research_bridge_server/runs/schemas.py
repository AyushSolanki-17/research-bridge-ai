"""Requests and responses of runs."""

from datetime import datetime
from typing import Any, Literal, TypedDict

from pydantic import BaseModel

from research_bridge_server.runs.models import (
    NumberSource,
    ResultRange,
    ResultVersion,
    Run,
    RunEvent,
    RunFile,
    RunResultRecord,
    RunState,
    RunWarning,
    SeriesPoint,
)

type StoredRunState = Literal["running", "finished", "failed"]


class CreateRunResultRequest(TypedDict, total=False):
    """One result attached when creating a run by hand."""

    name: str
    value: str | int | float
    unit: str | None
    source: NumberSource
    correct_count: int | None
    total_count: int | None


class CreateRunFileRequest(TypedDict):
    """Metadata for a file attached to a run."""

    name: str
    size: int
    sha256: str
    place: str


class CreateRunRequest(TypedDict, total=False):
    """A run typed by a person."""

    ticket: str | None
    experiment: str | None
    state: StoredRunState | RunState
    commit: str | None
    has_uncommitted_changes: bool
    changed_files: list[str]
    seed: int | None
    settings: dict[str, Any]
    environment: dict[str, Any]
    computer: str | None
    results: list[CreateRunResultRequest]
    files: list[CreateRunFileRequest]
    sent_by: NumberSource


class CorrectResultRequest(TypedDict):
    """Body of POST /runs/{id}/correct."""

    result: str
    value: str | int | float
    reason: str


class InvalidateRunRequest(TypedDict):
    """Body of POST /runs/{id}/invalidate."""

    reason: str


class ResultVersionResponse(BaseModel):
    """One version of a run result."""

    value: str
    source: NumberSource
    reason: str | None
    at: datetime

    @classmethod
    def of(cls, version: ResultVersion) -> "ResultVersionResponse":
        """Build the answer for one result version."""
        return cls(
            value=version.value,
            source=version.source,
            reason=version.reason,
            at=version.at,
        )


class ResultRangeResponse(BaseModel):
    """Range or Wilson interval for a run result."""

    kind: str
    low: float
    high: float
    note: str

    @classmethod
    def of(cls, result_range: ResultRange) -> "ResultRangeResponse":
        """Build the answer for a result range."""
        return cls(
            kind=result_range.kind,
            low=result_range.low,
            high=result_range.high,
            note=result_range.note,
        )


class RunResultResponse(BaseModel):
    """A result of a run as returned by the API."""

    id: str
    name: str
    value: str
    unit: str | None
    source: NumberSource
    versions: list[ResultVersionResponse]
    range: ResultRangeResponse | None
    run_count: int

    @classmethod
    def of(cls, result: RunResultRecord) -> "RunResultResponse":
        """Build the answer for a run result."""
        return cls(
            id=result.id,
            name=result.name,
            value=result.value,
            unit=result.unit,
            source=result.source,
            versions=[ResultVersionResponse.of(v) for v in result.versions],
            range=ResultRangeResponse.of(result.range) if result.range is not None else None,
            run_count=result.run_count,
        )


class RunFileResponse(BaseModel):
    """File metadata attached to a run."""

    id: str
    name: str
    size: int
    sha256: str
    place: str
    created_at: datetime

    @classmethod
    def of(cls, item: RunFile) -> "RunFileResponse":
        """Build the answer for a run file."""
        return cls(
            id=item.id,
            name=item.name,
            size=item.size,
            sha256=item.sha256,
            place=item.place,
            created_at=item.created_at,
        )


class RunResponse(BaseModel):
    """A run as a caller gets it."""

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
    results: list[RunResultResponse]
    files: list[RunFileResponse]
    warnings: list[RunWarning]
    sent_by: NumberSource
    invalidated_reason: str | None = None
    recount: dict[str, Any] | None = None

    @classmethod
    def of(cls, run: Run) -> "RunResponse":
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
            results=[RunResultResponse.of(r) for r in run.results],
            files=[RunFileResponse.of(f) for f in run.files],
            warnings=list(run.warnings),
            sent_by=run.sent_by,
            invalidated_reason=run.invalidated_reason,
            recount=run.recount,
        )


class RunEventResponse(BaseModel):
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
    def of(cls, event: RunEvent) -> "RunEventResponse":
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


class SeriesPointResponse(BaseModel):
    """One point in a downsampled metric series."""

    number: int
    step: int | None
    value: float
    at: datetime

    @classmethod
    def of(cls, point: SeriesPoint) -> "SeriesPointResponse":
        """Build the answer for one series point."""
        return cls(number=point.number, step=point.step, value=point.value, at=point.at)

"""A run with its results, files and warnings."""

from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import StrEnum
from typing import Any

NO_NEWS_AFTER = timedelta(minutes=10)


class RunState(StrEnum):
    """Lifecycle state of a run."""

    RUNNING = "running"
    FINISHED = "finished"
    FAILED = "failed"
    NO_NEWS = "no_news"
    NOT_VALID = "not_valid"


class NumberSource(StrEnum):
    """Where a number came from."""

    COUNTED_AGAIN = "counted_again"
    SENT_BY_SCRIPT = "sent_by_script"
    REPORTED_BY_AGENT = "reported_by_agent"
    TYPED_BY_PERSON = "typed_by_person"


class RunWarning(StrEnum):
    """Server-computed warnings on a run."""

    NO_COMMIT = "no_commit"
    CODE_NOT_COMMITTED = "code_not_committed"
    NO_SEED = "no_seed"
    ONLY_ONE_RUN = "only_one_run"
    NO_NEWS = "no_news"


@dataclass(frozen=True, slots=True)
class ResultVersion:
    """One recorded version of a run result."""

    value: str
    source: NumberSource
    reason: str | None
    at: datetime


@dataclass(frozen=True, slots=True)
class ResultRange:
    """Range summary for a result across runs or a single-run Wilson interval."""

    kind: str
    low: float
    high: float
    note: str


@dataclass(frozen=True, slots=True)
class RunResultRecord:
    """A result belonging to one run, with its full version history."""

    id: str
    name: str
    value: str
    unit: str | None
    source: NumberSource
    versions: tuple[ResultVersion, ...]
    range: ResultRange | None
    run_count: int


@dataclass(frozen=True, slots=True)
class NewResult:
    """A result to save, with why its first version has this value."""

    project_id: str
    run_id: str
    name: str
    value: str
    source: NumberSource
    reason: str
    at: datetime
    unit: str | None = None
    correct_count: int | None = None
    total_count: int | None = None


@dataclass(frozen=True, slots=True)
class RunFile:
    """Metadata for a file attached to a run. Contents are stored separately."""

    id: str
    name: str
    size: int
    sha256: str
    place: str
    created_at: datetime


@dataclass(frozen=True, slots=True)
class RunEvent:
    """One numbered event sent by or recorded for a run."""

    id: str
    run_id: str
    number: int
    kind: str
    name: str | None
    step: int | None
    value: float | None
    payload: dict[str, Any]
    at: datetime


@dataclass(frozen=True, slots=True)
class SeriesPoint:
    """One plotted point in a run metric series."""

    number: int
    step: int | None
    value: float
    at: datetime


@dataclass(frozen=True, slots=True)
class Run:
    """One run with its provenance, results, files, and computed warnings."""

    id: str
    project_id: str
    number: int
    state: RunState
    ticket: str | None
    experiment: str | None
    commit: str | None
    has_uncommitted_changes: bool
    changed_files: tuple[str, ...]
    seed: int | None
    settings: dict[str, Any]
    environment: dict[str, Any]
    computer: str | None
    started_at: datetime
    ended_at: datetime | None
    last_signal_at: datetime
    results: tuple[RunResultRecord, ...]
    files: tuple[RunFile, ...]
    warnings: tuple[RunWarning, ...]
    sent_by: NumberSource
    invalidated_reason: str | None = None
    recount: dict[str, Any] | None = None


@dataclass(frozen=True, slots=True)
class ExcludedRun:
    """A not_valid run excluded from comparison averages."""

    id: str
    number: int
    state: RunState
    reason: str | None


@dataclass(frozen=True, slots=True)
class ComparedRunRow:
    """One row in a run comparison table."""

    id: str
    number: int
    state: RunState
    commit: str | None
    seed: int | None
    settings: dict[str, Any]
    results: dict[str, str | None]


@dataclass(frozen=True, slots=True)
class RunComparison:
    """Comparison of multiple runs side by side."""

    runs: tuple[ComparedRunRow, ...]
    result_columns: tuple[str, ...]
    differing_settings: dict[str, dict[str, Any]]
    averages: dict[str, float | None]
    excluded_runs: tuple[ExcludedRun, ...]


def effective_state(stored_state: RunState, last_signal_at: datetime, now: datetime) -> RunState:
    """Compute the shown state. A silent running run becomes no_news, never failed."""
    if stored_state is RunState.RUNNING and (now - last_signal_at) > NO_NEWS_AFTER:
        return RunState.NO_NEWS
    return stored_state


def compute_warnings(
    *,
    commit: str | None,
    has_uncommitted_changes: bool,
    seed: int | None,
    group_run_count: int,
    state: RunState,
) -> tuple[RunWarning, ...]:
    """Compute warnings for a run from its provenance and state."""
    warnings: list[RunWarning] = []
    if not (commit and commit.strip()):
        warnings.append(RunWarning.NO_COMMIT)
    if has_uncommitted_changes:
        warnings.append(RunWarning.CODE_NOT_COMMITTED)
    if seed is None:
        warnings.append(RunWarning.NO_SEED)
    if group_run_count == 1:
        warnings.append(RunWarning.ONLY_ONE_RUN)
    if state is RunState.NO_NEWS:
        warnings.append(RunWarning.NO_NEWS)
    return tuple(warnings)

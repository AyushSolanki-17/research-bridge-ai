"""Run records, states, warnings, series downsampling, Wilson interval, and comparison."""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import StrEnum
from math import isfinite, sqrt
from typing import Any

NO_NEWS_AFTER = timedelta(minutes=10)
MAX_SERIES_POINTS = 1000
WILSON_Z_95 = 1.959963984540054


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


def parse_float(value: str) -> float | None:
    """Parse a finite string result into a float, or return None if not numeric."""
    try:
        parsed = float(value)
    except ValueError:
        return None
    return parsed if isfinite(parsed) else None


def wilson_interval_95(correct: int, total: int) -> ResultRange | None:
    """Return the 95% Wilson score interval for a proportion of right answers."""
    if total <= 0 or correct < 0 or correct > total:
        return None
    z = WILSON_Z_95
    z2 = z * z
    p = correct / total
    denominator = 1.0 + z2 / total
    center = (p + z2 / (2.0 * total)) / denominator
    margin = (z * sqrt((p * (1.0 - p) + z2 / (4.0 * total)) / total)) / denominator
    low = max(0.0, center - margin)
    high = min(1.0, center + margin)
    return ResultRange(
        kind="wilson_95",
        low=low,
        high=high,
        note=f"95% Wilson interval from one run ({correct}/{total} right answers).",
    )


MIN_RANGE_RUNS = 2
MIN_DOWNSAMPLE_POINTS = 4


def compute_result_range(
    values: Sequence[str],
    *,
    correct_count: int | None = None,
    total_count: int | None = None,
) -> ResultRange | None:
    """Return min/max across multiple runs, or 95% Wilson interval for one share."""
    numeric = [parsed for parsed in (parse_float(v) for v in values) if parsed is not None]
    if len(numeric) >= MIN_RANGE_RUNS:
        return ResultRange(
            kind="min_max",
            low=min(numeric),
            high=max(numeric),
            note=f"Lowest and highest across {len(numeric)} runs.",
        )
    if len(values) == 1 and correct_count is not None and total_count is not None:
        return wilson_interval_95(correct_count, total_count)
    return None


def _fill_interior_indices(keep: set[int], total: int, max_points: int) -> None:
    """Add evenly spaced interior indices until keep reaches max_points."""
    remaining = max_points - len(keep)
    if remaining <= 0:
        return
    span = total - 2
    if span <= remaining:
        keep.update(range(1, total - 1))
        return
    step = span / remaining
    for slot in range(remaining):
        idx = 1 + int(slot * step)
        if idx < total - 1:
            keep.add(idx)
    for idx in range(1, total - 1):
        if len(keep) >= max_points:
            break
        keep.add(idx)


def downsample_series(
    points: Sequence[SeriesPoint],
    max_points: int = MAX_SERIES_POINTS,
) -> tuple[SeriesPoint, ...]:
    """Return at most max_points, always keeping first, last, lowest, and highest."""
    total = len(points)
    if total <= max_points:
        return tuple(points)
    if max_points <= MIN_DOWNSAMPLE_POINTS:
        return tuple(points[:max_points])

    min_idx = min(range(total), key=lambda i: points[i].value)
    max_idx = max(range(total), key=lambda i: points[i].value)
    must_keep = {0, total - 1, min_idx, max_idx}
    _fill_interior_indices(must_keep, total, max_points)
    return tuple(points[i] for i in sorted(must_keep))


def _differing_settings(runs: Sequence[Run]) -> dict[str, dict[str, Any]]:
    """Return setting keys whose values differ across runs."""
    setting_keys = sorted({key for run in runs for key in run.settings})
    differing: dict[str, dict[str, Any]] = {}
    for key in setting_keys:
        values_by_run = {run.id: run.settings.get(key) for run in runs}
        first = next(iter(values_by_run.values()), None)
        if any(value != first for value in values_by_run.values()):
            differing[key] = values_by_run
    return differing


def compute_comparison(runs: Sequence[Run]) -> RunComparison:
    """Compare runs as rows, results as columns, differing settings, and valid averages."""
    columns = tuple(sorted({r.name for run in runs for r in run.results}))
    rows: list[ComparedRunRow] = []
    excluded: list[ExcludedRun] = []
    numeric_by_col: dict[str, list[float]] = {col: [] for col in columns}

    for run in runs:
        result_map = {r.name: r.value for r in run.results}
        row_results = {col: result_map.get(col) for col in columns}
        rows.append(
            ComparedRunRow(
                id=run.id,
                number=run.number,
                state=run.state,
                commit=run.commit,
                seed=run.seed,
                settings=dict(run.settings),
                results=row_results,
            )
        )
        if run.state is RunState.NOT_VALID:
            excluded.append(
                ExcludedRun(
                    id=run.id,
                    number=run.number,
                    state=run.state,
                    reason=run.invalidated_reason,
                )
            )
            continue
        for col in columns:
            val = row_results[col]
            parsed = parse_float(val) if val is not None else None
            if parsed is not None:
                numeric_by_col[col].append(parsed)

    averages: dict[str, float | None] = {
        col: (sum(vals) / len(vals) if vals else None) for col, vals in numeric_by_col.items()
    }
    return RunComparison(
        runs=tuple(rows),
        result_columns=columns,
        differing_settings=_differing_settings(runs),
        averages=averages,
        excluded_runs=tuple(excluded),
    )

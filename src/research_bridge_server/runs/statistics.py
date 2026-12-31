"""Ranges, plotted series and comparisons of runs. Pure functions."""

from collections.abc import Sequence
from math import isfinite, sqrt
from typing import Any

from research_bridge_server.runs.models import (
    ComparedRunRow,
    ExcludedRun,
    ResultRange,
    Run,
    RunComparison,
    RunState,
    SeriesPoint,
)

MAX_SERIES_POINTS = 1000
MIN_RANGE_RUNS = 2
MIN_DOWNSAMPLE_POINTS = 4
WILSON_Z_95 = 1.959963984540054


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
    columns = tuple(sorted({result.name for run in runs for result in run.results}))
    rows = tuple(_compared_row(run, columns) for run in runs)
    counted = [row for row in rows if row.state is not RunState.NOT_VALID]
    return RunComparison(
        runs=rows,
        result_columns=columns,
        differing_settings=_differing_settings(runs),
        averages={column: _average([row.results[column] for row in counted]) for column in columns},
        excluded_runs=tuple(
            ExcludedRun(run.id, run.number, run.state, run.invalidated_reason)
            for run in runs
            if run.state is RunState.NOT_VALID
        ),
    )


def _compared_row(run: Run, columns: Sequence[str]) -> ComparedRunRow:
    values = {result.name: result.value for result in run.results}
    return ComparedRunRow(
        id=run.id,
        number=run.number,
        state=run.state,
        commit=run.commit,
        seed=run.seed,
        settings=dict(run.settings),
        results={column: values.get(column) for column in columns},
    )


def _average(values: Sequence[str | None]) -> float | None:
    """Average the numbers. A missing or worded result is left out, never counted as zero."""
    numbers = [parse_float(value) for value in values if value is not None]
    counted = [number for number in numbers if number is not None]
    return sum(counted) / len(counted) if counted else None

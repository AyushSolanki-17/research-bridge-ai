"""Counts scores from answers. Pure functions."""

from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from math import isfinite

PERCENT_METRICS = frozenset({"accuracy", "exact_match", "macro_f1"})
_PERCENT_THRESHOLD = 1.0
_PERCENT_TOLERANCE = 0.05
_UNIT_TOLERANCE = 0.001


@dataclass(frozen=True, slots=True)
class AnswerItem:
    """The last answer that a run gave for one document."""

    predicted: str | None
    expected: str | None
    is_right: bool | None


def is_percent(metric_name: str, sent: float | None) -> bool:
    """Whether the script sent this score as a percentage, such as 81.4 for 0.814."""
    is_share = metric_name.strip().lower() in PERCENT_METRICS
    return is_share and sent is not None and sent > _PERCENT_THRESHOLD


def compute_score(
    metric_name: str,
    unique_rows: Sequence[AnswerItem],
    *,
    as_percent: bool = False,
) -> tuple[float | None, str | None]:
    """Compute a supported score from unique answers, or explain why it cannot be counted."""
    metric = metric_name.strip().lower()
    if metric not in SUPPORTED_METRICS:
        return None, "Cannot be counted here."
    if not unique_rows:
        return None, "No answers to count."

    score = _METRICS[metric](unique_rows)
    if score is None:
        return None, "Cannot be counted here."
    if as_percent and metric in PERCENT_METRICS:
        return round(score * 100.0, 4), None
    return round(score, 6), None


def differs_beyond_rounding(sent: float, counted: float, *, as_percent: bool) -> bool:
    """Whether two scores differ by more than rounding explains."""
    return abs(sent - counted) > (_PERCENT_TOLERANCE if as_percent else _UNIT_TOLERANCE)


def format_score(value: float, sent: float, *, as_percent: bool) -> str:
    """Write a counted score with as many decimals as the one that was sent."""
    if not as_percent:
        return f"{round(value, 4)}"
    return f"{round(value, 1 if round(sent, 1) == sent else 2)}"


def _accuracy(rows: Sequence[AnswerItem]) -> float | None:
    right = 0
    counted = 0
    for row in rows:
        if row.is_right is not None:
            right += 1 if row.is_right else 0
            counted += 1
        elif row.predicted is not None and row.expected is not None:
            right += 1 if row.predicted == row.expected else 0
            counted += 1
    return (right / counted) if counted else None


def _exact_match(rows: Sequence[AnswerItem]) -> float | None:
    right = 0
    counted = 0
    for row in rows:
        if row.predicted is not None and row.expected is not None:
            right += 1 if row.predicted.strip() == row.expected.strip() else 0
            counted += 1
        elif row.is_right is not None:
            right += 1 if row.is_right else 0
            counted += 1
    return (right / counted) if counted else None


def _macro_f1(rows: Sequence[AnswerItem]) -> float | None:
    """Average the F1 of every label. Each answer is read once, however many labels there are."""
    pairs = [
        (row.predicted, row.expected)
        for row in rows
        if row.predicted is not None and row.expected is not None
    ]
    if not pairs:
        return None
    right = Counter(predicted for predicted, expected in pairs if predicted == expected)
    # A label appears twice for each right answer and once for each wrong one: 2 tp + fp + fn.
    seen = Counter(label for pair in pairs for label in pair)
    return sum(2 * right[label] / count for label, count in seen.items()) / len(seen)


def _mean_absolute_error(rows: Sequence[AnswerItem]) -> float | None:
    errors: list[float] = []
    for row in rows:
        if row.predicted is None or row.expected is None:
            continue
        try:
            err = abs(float(row.predicted) - float(row.expected))
        except ValueError:
            return None
        if not isfinite(err):
            return None
        errors.append(err)
    return (sum(errors) / len(errors)) if errors else None


_METRICS = {
    "accuracy": _accuracy,
    "exact_match": _exact_match,
    "macro_f1": _macro_f1,
    "mae": _mean_absolute_error,
    "mean_absolute_error": _mean_absolute_error,
}
SUPPORTED_METRICS = frozenset(_METRICS)

"""What an event must look like before it is saved."""

from collections.abc import Callable, Mapping
from datetime import UTC, datetime
from math import isfinite
from typing import Any

_INT32_MIN = -2_147_483_648
_INT32_MAX = 2_147_483_647
_INT64_MAX = 9_223_372_036_854_775_807
_MAX_EVENT_TIMESTAMP = 4_102_444_800.0  # Year 2100.

type Event = dict[str, Any]


def is_whole_number(value: object, low: int, high: int) -> bool:
    """Whether this is an integer in the range. True and False are not numbers here."""
    return isinstance(value, int) and not isinstance(value, bool) and low <= value <= high


def is_finite_number(value: object) -> bool:
    """Whether this is a number that can be saved and compared."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return False
    try:
        return isfinite(float(value))
    except OverflowError:
        return False


def _is_filled_text(value: object) -> bool:
    return isinstance(value, str) and bool(value.strip())


# For each field: what it must be, and what to say when it is not.
type _FieldRule = tuple[str, Callable[[object], bool], str]
_REQUIRED_FIELDS: tuple[_FieldRule, ...] = (
    ("run_id", _is_filled_text, "Event needs a non-empty string run_id."),
    (
        "number",
        lambda value: is_whole_number(value, 0, _INT32_MAX),
        "Event needs a non-negative integer number.",
    ),
    ("kind", _is_filled_text, "Event needs a non-empty string kind."),
)
_OPTIONAL_FIELDS: tuple[_FieldRule, ...] = (
    ("settings", lambda value: isinstance(value, dict), "Event settings must be a JSON object."),
    (
        "environment",
        lambda value: isinstance(value, dict),
        "Event environment must be a JSON object.",
    ),
    (
        "changed_files",
        lambda value: isinstance(value, list),
        "Event changed_files must be a list.",
    ),
    (
        "step",
        lambda value: is_whole_number(value, _INT32_MIN, _INT32_MAX),
        "Event step must fit in a 32-bit integer.",
    ),
)
# For each kind: a field that must be right when it is sent, also when it is null.
_FIELDS_OF_KIND: Mapping[str, _FieldRule] = {
    "metric": ("value", is_finite_number, "Metric value must be a finite number."),
    "file": (
        "size",
        lambda value: is_whole_number(value, 0, _INT64_MAX),
        "File size must be a non-negative integer.",
    ),
    "predictions": (
        "rows",
        lambda value: isinstance(value, list),
        "Predictions rows must be a list.",
    ),
}


def find_problem(event: object) -> str | None:
    """Return what is wrong with an event in plain words, or None."""
    if not isinstance(event, dict):
        return "Event must be a JSON object."
    for name, fits, problem in _REQUIRED_FIELDS:
        if not fits(event.get(name)):
            return problem
    for name, fits, problem in _OPTIONAL_FIELDS:
        if event.get(name) is not None and not fits(event[name]):
            return problem
    of_kind = _FIELDS_OF_KIND.get(event["kind"])
    if of_kind is None:
        return None
    name, fits, problem = of_kind
    return problem if name in event and not fits(event[name]) else None


def event_time(event: Mapping[str, Any], now: datetime) -> datetime:
    """Return when the script says it happened, or now if it does not say so usably."""
    sent = event.get("ts")
    if is_finite_number(sent) and 0 < float(sent) < _MAX_EVENT_TIMESTAMP:  # type: ignore[arg-type]
        return datetime.fromtimestamp(float(sent), tz=UTC)  # type: ignore[arg-type]
    return now


def past_event_time(event: Mapping[str, Any], now: datetime) -> datetime:
    """As `event_time`, but never in the future.

    A run sent later from a file keeps its own times. The last signal is always the server's time,
    so a wrong clock cannot hide that a run went silent.
    """
    return min(event_time(event, now), now)

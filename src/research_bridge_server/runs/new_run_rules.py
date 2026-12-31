"""Checks a run that a person types or imports, before anything is saved."""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from math import isfinite
from typing import Any

from research_bridge_server.runs.exceptions import RunInvalid
from research_bridge_server.runs.models import NumberSource, RunState
from research_bridge_server.runs.schemas import (
    CreateRunFileRequest,
    CreateRunRequest,
    CreateRunResultRequest,
)

_ALLOWED_SOURCES = frozenset({NumberSource.TYPED_BY_PERSON, NumberSource.REPORTED_BY_AGENT})


@dataclass(frozen=True, slots=True)
class CheckedResult:
    """A result that can be saved."""

    name: str
    value: str
    unit: str | None
    source: NumberSource
    correct_count: int | None
    total_count: int | None


@dataclass(frozen=True, slots=True)
class CheckedRun:
    """A run that can be saved, once its ticket and experiment are found."""

    ticket_id: str | None
    experiment_id: str | None
    state: RunState
    sent_by: NumberSource
    fields: dict[str, Any]
    results: tuple[CheckedResult, ...]
    files: tuple[dict[str, Any], ...]

    def to_row(self, now: datetime) -> dict[str, Any]:
        """Return the values that are saved for the run itself."""
        return {
            **self.fields,
            "ticket_id": self.ticket_id,
            "experiment_id": self.experiment_id,
            "state": self.state.value,
            "sent_by": self.sent_by.value,
            "started_at": now,
            "ended_at": None if self.state is RunState.RUNNING else now,
            "last_signal_at": now,
            "created_at": now,
        }


def check_new_run(new: CreateRunRequest) -> CheckedRun:
    """Return the run ready to save. Raises RunInvalid."""
    ticket_id = new.get("ticket") or None
    experiment_id = new.get("experiment") or None
    if not ticket_id and not experiment_id:
        raise RunInvalid("A run needs a ticket, an experiment, or both.")
    state = RunState(new.get("state", RunState.FINISHED))
    if state in {RunState.NO_NEWS, RunState.NOT_VALID}:
        raise RunInvalid(f"A new run cannot start in state {state.value}.")
    sent_by = NumberSource(new.get("sent_by", NumberSource.TYPED_BY_PERSON))
    if sent_by not in _ALLOWED_SOURCES:
        raise RunInvalid(
            "A typed run may only use sent_by 'typed_by_person' or 'reported_by_agent'."
        )
    return CheckedRun(
        ticket_id=ticket_id,
        experiment_id=experiment_id,
        state=state,
        sent_by=sent_by,
        fields={
            "commit": new.get("commit"),
            "has_uncommitted_changes": bool(new.get("has_uncommitted_changes", False)),
            "changed_files": list(new.get("changed_files", [])),
            "seed": new.get("seed"),
            "settings": dict(new.get("settings", {})),
            "environment": dict(new.get("environment", {})),
            "computer": new.get("computer"),
        },
        results=_check_results(new.get("results", []), sent_by),
        files=tuple(_check_file(file) for file in new.get("files", [])),
    )


def _check_results(
    results: Sequence[CreateRunResultRequest], default_source: NumberSource
) -> tuple[CheckedResult, ...]:
    checked: dict[str, CheckedResult] = {}
    for result in results:
        name = str(result.get("name", "")).strip()
        if not name:
            raise RunInvalid("Every result needs a name.")
        if name in checked:
            raise RunInvalid(f"Duplicate result name {name!r} in one run.")
        if "value" not in result:
            raise RunInvalid(f"Result {name!r} needs a value.")
        source = NumberSource(result.get("source", default_source))
        if source not in _ALLOWED_SOURCES:
            raise RunInvalid(
                f"Result {name!r} may only use source 'typed_by_person' or 'reported_by_agent'."
            )
        checked[name] = CheckedResult(
            name=name,
            value=check_result_value(result["value"]),
            unit=result.get("unit"),
            source=source,
            correct_count=result.get("correct_count"),
            total_count=result.get("total_count"),
        )
    return tuple(checked.values())


def _check_file(file: CreateRunFileRequest) -> dict[str, Any]:
    if int(file["size"]) < 0:
        raise RunInvalid(f"File {file['name']!r} cannot have a negative size.")
    return {key: file[key] for key in ("name", "size", "sha256", "place")}


def check_result_value(value: object) -> str:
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

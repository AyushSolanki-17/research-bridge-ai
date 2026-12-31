"""Validated request bodies for runs."""

from typing import Any, Literal, TypedDict

from research_bridge_server.runs.models import NumberSource, RunState

type StoredRunState = Literal["running", "finished", "failed"]


class NewRunResult(TypedDict, total=False):
    """One result attached when creating a run by hand."""

    name: str
    value: str | int | float
    unit: str | None
    source: NumberSource
    correct_count: int | None
    total_count: int | None


class NewRunFile(TypedDict):
    """Metadata for a file attached to a run."""

    name: str
    size: int
    sha256: str
    place: str


class NewRun(TypedDict, total=False):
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
    results: list[NewRunResult]
    files: list[NewRunFile]
    sent_by: NumberSource


class CorrectResult(TypedDict):
    """Body of POST /runs/{id}/correct."""

    result: str
    value: str | int | float
    reason: str


class InvalidateRun(TypedDict):
    """Body of POST /runs/{id}/invalidate."""

    reason: str

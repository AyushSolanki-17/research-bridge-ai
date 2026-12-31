"""Saves the events that scripts send, and what they mean for a run."""

from collections import defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from itertools import batched
from typing import Any
from uuid import uuid4

from sqlalchemy import Connection

from research_bridge_server.core.exceptions import ProductError
from research_bridge_server.run_ingestion.event_effects import EventEffects
from research_bridge_server.run_ingestion.event_rules import (
    Event,
    event_time,
    find_problem,
    is_finite_number,
    past_event_time,
)
from research_bridge_server.run_ingestion.exceptions import (
    ProjectNotReceiving,
    RunHasTooManyEvents,
    ScriptKeyForOtherProject,
    TargetUnknown,
)
from research_bridge_server.run_ingestion.target_repository import Target, TargetRepository
from research_bridge_server.runs.events import RunListener, RunReceived
from research_bridge_server.runs.models import NumberSource, RunEvent
from research_bridge_server.runs.run_recorder import RunRecorder

MAX_EVENTS_PER_RUN = 2_000_000
_EVENTS_AT_ONCE = 1_000

type NumberedEvent = tuple[int, Event]


@dataclass(frozen=True, slots=True)
class RunSource:
    """Who sends the events, and what they may reach."""

    organization_id: str
    allowed_project_id: str | None
    created_by: str
    listeners: tuple[RunListener, ...]


@dataclass(slots=True)
class IngestSummary:
    """What happened to the events. An error has the number of its line."""

    accepted: int = 0
    duplicates: int = 0
    errors: list[tuple[int, str]] = field(default_factory=list)


class RunIngestion:
    """Saves events in groups, inside one transaction.

    A group costs a few queries, however many events it has. Only a result, a file or answers
    need queries of their own.
    """

    def __init__(self, connection: Connection, source: RunSource, now: datetime) -> None:
        self._connection = connection
        self._source = source
        self._now = now
        self._runs = RunRecorder(connection, source.organization_id)
        self._targets = TargetRepository(connection, source.organization_id)
        self._effects = EventEffects(connection, source.organization_id, now)
        self._projects: dict[str, str] = {}
        self._event_counts: dict[str, int] = {}

    def save(self, events: Iterable[NumberedEvent], *, skip_refused: bool = False) -> IngestSummary:
        """Save events. One that is already there is counted, not saved again.

        With `skip_refused` a refused event becomes an error of its line. Without it this raises
        ScriptKeyForOtherProject, ProjectNotReceiving, RunIdTaken or RunHasTooManyEvents, and the
        caller's transaction must undo the events before it.
        """
        summary = IngestSummary()
        for group in batched(events, _EVENTS_AT_ONCE, strict=False):
            self._save_group(group, summary, skip_refused=skip_refused)
        return summary

    def count_known(self, events: Iterable[NumberedEvent]) -> int:
        """Return how many of these events would not be saved, because they are there already."""
        known = 0
        for group in batched(events, _EVENTS_AT_ONCE, strict=False):
            numbers = self._known_numbers([event for _, event in group])
            for _, event in group:
                known += event["number"] in numbers[event["run_id"]]
                numbers[event["run_id"]].add(event["number"])
        return known

    def _save_group(
        self, group: Sequence[NumberedEvent], summary: IngestSummary, *, skip_refused: bool
    ) -> None:
        usable: list[NumberedEvent] = []
        for line, event in group:
            problem = find_problem(event)
            if problem is None:
                usable.append((line, event))
            else:
                summary.errors.append((line, problem))

        numbers = self._known_numbers([event for _, event in usable])
        fresh: list[Event] = []
        for line, event in usable:
            run_id, number = event["run_id"], event["number"]
            try:
                self._open_run(event)
                if number in numbers[run_id]:
                    summary.duplicates += 1
                    continue
                self._count_one_more(run_id)
            except ProductError as error:
                if not skip_refused and not isinstance(error, TargetUnknown):
                    raise
                summary.errors.append((line, str(error)))
                continue
            numbers[run_id].add(number)
            fresh.append(event)
        self._save_fresh(fresh, summary)

    def _save_fresh(self, events: Sequence[Event], summary: IngestSummary) -> None:
        rows = [_to_run_event(event, self._now) for event in events]
        saved = self._runs.add_events(rows, self._projects)
        # Another request can have saved the same event a moment ago.
        accepted = [event for event, row in zip(events, rows, strict=True) if row.id in saved]
        summary.accepted += len(accepted)
        summary.duplicates += len(events) - len(accepted)
        self._effects.apply(accepted, self._projects)

    def _known_numbers(self, events: Sequence[Event]) -> dict[str, set[int]]:
        wanted: dict[str, set[int]] = defaultdict(set)
        for event in events:
            wanted[event["run_id"]].add(event["number"])
        return {
            run_id: self._runs.known_numbers(run_id, numbers) for run_id, numbers in wanted.items()
        }

    def _count_one_more(self, run_id: str) -> None:
        if run_id not in self._event_counts:
            self._event_counts[run_id] = self._runs.count_events(run_id)
        if self._event_counts[run_id] >= MAX_EVENTS_PER_RUN:
            raise RunHasTooManyEvents(
                "This run reached the 2,000,000 event limit. Log less often or start a new run."
            )
        self._event_counts[run_id] += 1

    def _open_run(self, event: Event) -> None:
        """Find the event's run, or start it. Each run is looked up once."""
        run_id = event["run_id"]
        if run_id in self._projects:
            return
        project_id = self._runs.project_of(run_id)
        if project_id is not None:
            self._require_receiving(project_id)
        else:
            target = self._find_target(event)
            project_id = target.project_id
            self._require_receiving(project_id)
            # Another request can have started this run while we waited for the lock.
            if self._runs.project_of(run_id) is None:
                self._runs.add_run(project_id, self._new_run(event, target))
                self._announce(event, project_id)
        self._projects[run_id] = project_id

    def _find_target(self, event: Event) -> Target:
        name = str(event.get("target", "")).strip()
        if not name:
            raise TargetUnknown(
                f"Event {event['number']} for unknown run {event['run_id']} has no target."
            )
        target = self._targets.find(name)
        if target is None:
            raise TargetUnknown(f"Target {name!r} was not found.")
        return target

    def _require_receiving(self, project_id: str) -> None:
        if self._source.allowed_project_id not in {None, project_id}:
            raise ScriptKeyForOtherProject("This script key cannot send runs to another project.")
        if not self._targets.lock_if_active(project_id):
            raise ProjectNotReceiving(
                "This project is archived or deleted and cannot receive new runs."
            )

    def _new_run(self, event: Event, target: Target) -> dict[str, Any]:
        seed = event.get("seed")
        return {
            "id": event["run_id"],
            "state": "running",
            "ticket_id": target.ticket_id,
            "experiment_id": target.experiment_id,
            "commit": _text_or_none(event.get("commit")),
            "has_uncommitted_changes": bool(event.get("has_uncommitted_changes", False)),
            "changed_files": list(event.get("changed_files") or []),
            "seed": seed if isinstance(seed, int) and not isinstance(seed, bool) else None,
            "settings": dict(event.get("settings") or {}),
            "environment": dict(event.get("environment") or {}),
            "computer": _text_or_none(event.get("computer")),
            "sent_by": NumberSource.SENT_BY_SCRIPT.value,
            "started_at": past_event_time(event, self._now),
            "ended_at": None,
            "last_signal_at": self._now,
            "created_by": self._source.created_by,
            "created_at": self._now,
        }

    def _announce(self, event: Event, project_id: str) -> None:
        """Tell the listeners about a run whose script names an agent task."""
        task_id = event.get("task_id")
        if not isinstance(task_id, str) or not task_id:
            return
        received = RunReceived(self._source.organization_id, project_id, task_id, event["run_id"])
        for listener in self._source.listeners:
            listener(self._connection, received)


def _to_run_event(event: Event, now: datetime) -> RunEvent:
    name, value = event.get("name"), event.get("value")
    return RunEvent(
        id=str(uuid4()),
        run_id=event["run_id"],
        number=event["number"],
        kind=event["kind"],
        name=str(name) if name is not None else None,
        step=event.get("step"),
        value=float(value) if value is not None and is_finite_number(value) else None,
        payload=event,
        at=event_time(event, now),
    )


def _text_or_none(value: object) -> str | None:
    return value if isinstance(value, str) else None

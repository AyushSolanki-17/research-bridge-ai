"""What a saved event changes on its run."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import Connection

from research_bridge_server.run_ingestion.event_rules import (
    Event,
    is_finite_number,
    past_event_time,
)
from research_bridge_server.run_scoring.models import ScoredRun
from research_bridge_server.run_scoring.service import ScoringService
from research_bridge_server.runs.models import NewResult, NumberSource, RunState
from research_bridge_server.runs.run_recorder import RunRecorder

_ENDINGS = {"finish": RunState.FINISHED, "fail": RunState.FAILED}


@dataclass(frozen=True, slots=True)
class _Signal:
    """What a group of events says about whether a run still works."""

    state: RunState | None = None
    ended_at: datetime | None = None


class EventEffects:
    """Applies events in the order they were sent."""

    def __init__(self, connection: Connection, organization_id: str, now: datetime) -> None:
        self._runs = RunRecorder(connection, organization_id)
        self._scoring = ScoringService(connection, organization_id)
        self._now = now

    def apply(self, events: Sequence[Event], projects: Mapping[str, str]) -> None:
        """Save results, files and answers, then one sign of life for each run."""
        signals: dict[str, _Signal] = {}
        for event in events:
            run = ScoredRun(projects[event["run_id"]], event["run_id"])
            at = past_event_time(event, self._now)
            kind = event["kind"]
            signals.setdefault(run.run_id, _Signal())
            if kind in _ENDINGS:
                signals[run.run_id] = _Signal(_ENDINGS[kind], at)
            elif kind == "result":
                self._record_result(run, event, at)
            elif kind == "predictions":
                self._scoring.add_answers(run, event, at)
            elif kind == "file":
                self._record_file(run, event, at)
        for run_id, signal in signals.items():
            self._runs.record_signal(
                run_id, self._now, state=signal.state, ended_at=signal.ended_at
            )

    def _record_result(self, run: ScoredRun, event: Event, at: datetime) -> None:
        name = str(event["name"]).strip() if event.get("name") is not None else ""
        value = event.get("value")
        is_broken_number = isinstance(value, float) and not is_finite_number(value)
        if not name or "value" not in event or is_broken_number:
            return
        unit = event.get("unit")
        was_saved = self._runs.record_result(
            NewResult(
                project_id=run.project_id,
                run_id=run.run_id,
                name=name,
                value=str(value),
                source=NumberSource.SENT_BY_SCRIPT,
                reason="Sent by script",
                at=at,
                unit=unit if isinstance(unit, str) else None,
                correct_count=_count_or_none(event.get("correct_count")),
                total_count=_count_or_none(event.get("total_count")),
            )
        )
        if was_saved:
            self._scoring.recount_for_result(run, name, at)

    def _record_file(self, run: ScoredRun, event: Event, at: datetime) -> None:
        if not event.get("name") or not event.get("sha256"):
            return
        self._runs.add_file(
            {
                "project_id": run.project_id,
                "run_id": run.run_id,
                "name": str(event["name"]),
                "size": int(event.get("size", 0)),
                "sha256": str(event["sha256"]),
                "place": str(event.get("place", "")),
                "created_at": at,
            }
        )


def _count_or_none(value: object) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) else None

"""What scripts, imports and recounts may save on runs. People use RunService."""

from collections.abc import Collection, Mapping, Sequence
from datetime import datetime
from typing import Any

from sqlalchemy import Connection

from research_bridge_server.runs.event_repository import EventRepository
from research_bridge_server.runs.exceptions import RunIdTaken
from research_bridge_server.runs.file_repository import FileRepository
from research_bridge_server.runs.models import NewResult, NumberSource, RunEvent, RunState
from research_bridge_server.runs.repository import RunRepository
from research_bridge_server.runs.result_repository import ResultRepository

_NOT_FOR_SCRIPTS = frozenset({NumberSource.TYPED_BY_PERSON, NumberSource.COUNTED_AGAIN})


class RunRecorder:
    """Saves what a script sends, inside one transaction."""

    def __init__(self, connection: Connection, organization_id: str) -> None:
        self._runs = RunRepository(connection, organization_id)
        self._events = EventRepository(connection, organization_id)
        self._results = ResultRepository(connection, organization_id)
        self._files = FileRepository(connection, organization_id)

    def project_of(self, run_id: str) -> str | None:
        """Return the project of a run, or None if there is no such run here."""
        row = self._runs.find(run_id)
        return str(row.project_id) if row is not None else None

    def add_run(self, project_id: str, row: Mapping[str, Any]) -> None:
        """Save a run that a script started. Lock its project first. Raises RunIdTaken."""
        number = self._runs.next_number(project_id)
        if not self._runs.add_if_new({**row, "project_id": project_id, "number": number}):
            raise RunIdTaken("This run_id is already in use. Start the run again for a new one.")

    def count_events(self, run_id: str) -> int:
        """Return how many events a run has."""
        return self._events.count(run_id)

    def known_numbers(self, run_id: str, numbers: Collection[int]) -> set[int]:
        """Return those of these event numbers that the run already has."""
        return self._events.known_numbers(run_id, numbers)

    def add_events(self, events: Sequence[RunEvent], projects: Mapping[str, str]) -> set[str]:
        """Save the events with new numbers. Return the IDs of those that were saved."""
        return self._events.add_new(events, projects)

    def record_signal(
        self,
        run_id: str,
        now: datetime,
        *,
        state: RunState | None = None,
        ended_at: datetime | None = None,
    ) -> None:
        """Note that the run gave a sign of life, and how it ended if it did."""
        self._runs.record_signal(
            run_id, last_signal_at=now, state=state.value if state else None, ended_at=ended_at
        )

    def record_result(self, new: NewResult) -> bool:
        """Save a value that a script sent. False if a person or a recount decided it before."""
        existing = self._results.find(new.run_id, new.name, lock=True)
        if existing is None:
            self._results.add_all([new])
            return True
        if existing.source in _NOT_FOR_SCRIPTS:
            return False
        if existing.value != new.value:
            self._results.add_version(
                result_id=str(existing.id),
                value=new.value,
                source=new.source.value,
                reason="Updated by script",
                at=new.at,
            )
        return True

    def add_file(self, row: Mapping[str, Any]) -> None:
        """Save what is known about a file of a run."""
        self._files.add_all([row])

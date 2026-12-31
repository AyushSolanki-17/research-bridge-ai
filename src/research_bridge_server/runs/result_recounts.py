"""What a recount reads and saves on a run and its results."""

from dataclasses import dataclass
from typing import Any

from sqlalchemy import Connection

from research_bridge_server.runs.event_repository import EventRepository
from research_bridge_server.runs.models import NewResult, NumberSource
from research_bridge_server.runs.recount_repository import RecountRepository
from research_bridge_server.runs.result_repository import ResultRepository


@dataclass(frozen=True, slots=True)
class SentResult:
    """A result as it is before a recount."""

    id: str
    value: str
    was_counted_again: bool
    first_sent_value: str | None


class ResultRecounts:
    """Saves recounted values as new versions, inside one transaction."""

    def __init__(self, connection: Connection, organization_id: str) -> None:
        self._recounts = RecountRepository(connection, organization_id)
        self._results = ResultRepository(connection, organization_id)
        self._events = EventRepository(connection, organization_id)

    def names_of(self, run_id: str) -> list[str]:
        """Return the names of a run's results."""
        return list(self._results.names_of(run_id))

    def find(self, run_id: str, name: str) -> SentResult | None:
        """Return a result, locked until the transaction ends."""
        row = self._results.find(run_id, name, lock=True)
        if row is None:
            return None
        return SentResult(
            id=str(row.id),
            value=str(row.value),
            was_counted_again=row.source == NumberSource.COUNTED_AGAIN.value,
            first_sent_value=self._results.first_sent_value(str(row.id)),
        )

    def save_value(self, existing: SentResult | None, counted: NewResult) -> None:
        """Save a recounted value: as a new version, or as a new result if there is none."""
        if existing is None:
            self._results.add_all([counted])
        elif existing.value != counted.value:
            self._results.add_version(
                result_id=existing.id,
                value=counted.value,
                source=counted.source.value,
                reason=counted.reason,
                at=counted.at,
            )

    def last_of(self, run_id: str) -> dict[str, Any] | None:
        """Return the summary of the last recount."""
        return self._recounts.last_recount(run_id)

    def save_summary(self, run_id: str, summary: dict[str, Any]) -> None:
        """Save the summary of a recount."""
        self._recounts.save_recount(run_id, summary)

    def clear_sent_answers(self, run_id: str) -> None:
        """Remove the private answers from the stored events. The events stay."""
        self._events.clear_answers(run_id)

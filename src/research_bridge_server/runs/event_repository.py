"""Reads and writes the numbered events of runs."""

from collections.abc import Collection, Mapping, Sequence
from typing import Any

from sqlalchemy import BigInteger, Connection, Row, any_, func, literal, select, update
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.dialects.postgresql import insert as pg_insert

from research_bridge_server.database.tables.runs import run_events_table
from research_bridge_server.runs.models import RunEvent


class EventRepository:
    """Events of one organization's runs."""

    def __init__(self, connection: Connection, organization_id: str) -> None:
        self._connection = connection
        self._organization_id = organization_id

    def add_new(self, events: Sequence[RunEvent], projects: Mapping[str, str]) -> set[str]:
        """Save the events whose number is new in their run. Return the IDs of those.

        `projects` gives the project of each run.
        """
        if not events:
            return set()
        statement = (
            pg_insert(run_events_table)
            .on_conflict_do_nothing(index_elements=["run_id", "number"])
            .returning(run_events_table.c.id)
        )
        rows = [
            {
                "id": event.id,
                "organization_id": self._organization_id,
                "project_id": projects[event.run_id],
                "run_id": event.run_id,
                "number": event.number,
                "kind": event.kind,
                "name": event.name,
                "step": event.step,
                "value": event.value,
                "payload": event.payload,
                "at": event.at,
            }
            for event in events
        ]
        return set(self._connection.scalars(statement, rows))

    def count(self, run_id: str) -> int:
        """Return how many events a run has."""
        found = self._connection.scalar(
            select(func.count())
            .select_from(run_events_table)
            .where(run_events_table.c.organization_id == self._organization_id)
            .where(run_events_table.c.run_id == run_id)
        )
        return int(found or 0)

    def known_numbers(self, run_id: str, numbers: Collection[int]) -> set[int]:
        """Return those of these event numbers that the run already has."""
        wanted = any_(literal(list(numbers), ARRAY(BigInteger)))
        return set(
            self._connection.scalars(
                select(run_events_table.c.number)
                .where(run_events_table.c.organization_id == self._organization_id)
                .where(run_events_table.c.run_id == run_id)
                .where(run_events_table.c.number == wanted)
            )
        )

    def list_all(
        self,
        run_id: str,
        *,
        after: int | None = None,
        kind: str | None = None,
        limit: int = 1000,
    ) -> Sequence[Row[tuple[Any, ...]]]:
        """Return events for a run in number order."""
        query = (
            select(run_events_table)
            .where(run_events_table.c.organization_id == self._organization_id)
            .where(run_events_table.c.run_id == run_id)
        )
        if after is not None:
            query = query.where(run_events_table.c.number > after)
        if kind is not None:
            query = query.where(run_events_table.c.kind == kind)
        return self._connection.execute(
            query.order_by(run_events_table.c.number.asc()).limit(limit)
        ).all()

    def list_metric(self, run_id: str, name: str) -> Sequence[Row[Any, Any, Any, Any]]:
        """Return numeric events for one metric name ordered by step and number."""
        return self._connection.execute(
            select(
                run_events_table.c.number,
                run_events_table.c.step,
                run_events_table.c.value,
                run_events_table.c.at,
            )
            .where(run_events_table.c.organization_id == self._organization_id)
            .where(run_events_table.c.run_id == run_id)
            .where(run_events_table.c.kind == "metric")
            .where(run_events_table.c.name == name)
            .where(run_events_table.c.value.is_not(None))
            .order_by(run_events_table.c.step.asc().nulls_last(), run_events_table.c.number.asc())
        ).all()

    def clear_answers(self, run_id: str) -> None:
        """Remove the private answers from the stored events of a run. The events stay."""
        payload = run_events_table.c.payload
        cleared = payload.concat(literal({"rows": [], "answers_deleted": True}, JSONB))
        self._connection.execute(
            update(run_events_table)
            .where(run_events_table.c.organization_id == self._organization_id)
            .where(run_events_table.c.run_id == run_id)
            .where(run_events_table.c.kind == "predictions")
            .values(payload=cleared)
        )

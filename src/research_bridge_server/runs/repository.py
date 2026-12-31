"""Reads and writes runs."""

from collections.abc import Collection, Mapping, Sequence
from datetime import datetime
from typing import Any

from sqlalchemy import Connection, Row, Select, case, func, insert, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert

from research_bridge_server.database.queries import is_one_of
from research_bridge_server.database.tables.experiments import experiments_table
from research_bridge_server.database.tables.runs import runs_table
from research_bridge_server.database.tables.tickets import tickets_table
from research_bridge_server.runs.models import RunState


class RunRepository:
    """Runs of one organization."""

    def __init__(self, connection: Connection, organization_id: str) -> None:
        self._connection = connection
        self._organization_id = organization_id

    def next_number(self, project_id: str) -> int:
        """Return the next sequential run number for a project."""
        current = self._connection.scalar(
            select(func.coalesce(func.max(runs_table.c.number), 0))
            .where(runs_table.c.organization_id == self._organization_id)
            .where(runs_table.c.project_id == project_id)
        )
        return int(current or 0) + 1

    def ticket_exists(self, project_id: str, ticket_id: str) -> bool:
        """Return True if the ticket belongs to this project and organization."""
        found = self._connection.scalar(
            select(tickets_table.c.id)
            .where(tickets_table.c.organization_id == self._organization_id)
            .where(tickets_table.c.project_id == project_id)
            .where(tickets_table.c.id == ticket_id)
        )
        return found is not None

    def experiment_exists(self, project_id: str, experiment_id: str) -> bool:
        """Return True if the experiment belongs to this project and organization."""
        found = self._connection.scalar(
            select(experiments_table.c.id)
            .where(experiments_table.c.organization_id == self._organization_id)
            .where(experiments_table.c.project_id == project_id)
            .where(experiments_table.c.id == experiment_id)
        )
        return found is not None

    def add_all(self, rows: Sequence[Mapping[str, Any]]) -> None:
        """Save new runs."""
        if rows:
            self._connection.execute(insert(runs_table), self._own(rows))

    def add_if_new(self, row: Mapping[str, Any]) -> bool:
        """Save a run under the ID that a script chose. False if any organization has it."""
        statement = pg_insert(runs_table).on_conflict_do_nothing().returning(runs_table.c.id)
        return self._connection.scalar(statement, self._own([row])[0]) is not None

    def find(self, run_id: str, *, lock: bool = False) -> Row[tuple[Any, ...]] | None:
        """Return one run row, or None if missing."""
        query: Select[tuple[Any, ...]] = (
            select(runs_table)
            .where(runs_table.c.organization_id == self._organization_id)
            .where(runs_table.c.id == run_id)
        )
        return self._connection.execute(query.with_for_update() if lock else query).first()

    def list_all(
        self,
        project_id: str,
        *,
        experiment_id: str | None = None,
        ticket_id: str | None = None,
    ) -> Sequence[Row[tuple[Any, ...]]]:
        """Return run rows for a project, newest number first."""
        query = (
            select(runs_table)
            .where(runs_table.c.organization_id == self._organization_id)
            .where(runs_table.c.project_id == project_id)
        )
        if experiment_id is not None:
            query = query.where(runs_table.c.experiment_id == experiment_id)
        if ticket_id is not None:
            query = query.where(runs_table.c.ticket_id == ticket_id)
        return self._connection.execute(query.order_by(runs_table.c.number.desc())).all()

    def list_by_ids(
        self, project_id: str, run_ids: Sequence[str]
    ) -> Sequence[Row[tuple[Any, ...]]]:
        """Return run rows matching the given IDs within a project."""
        return self._connection.execute(
            select(runs_table)
            .where(runs_table.c.organization_id == self._organization_id)
            .where(runs_table.c.project_id == project_id)
            .where(is_one_of(runs_table.c.id, run_ids))
            .order_by(runs_table.c.number.asc())
        ).all()

    def invalid_numbers(self, run_ids: Sequence[str]) -> list[int]:
        """Return the numbers of those of these runs that a person marked as not valid."""
        found = self._connection.scalars(
            select(runs_table.c.number)
            .where(runs_table.c.organization_id == self._organization_id)
            .where(is_one_of(runs_table.c.id, run_ids))
            .where(runs_table.c.state == RunState.NOT_VALID.value)
            .order_by(runs_table.c.number)
        )
        return list(found)

    def invalidate(self, run_id: str, reason: str, at: datetime) -> None:
        """Mark a run as not_valid with a reason."""
        self._connection.execute(
            update(runs_table)
            .where(runs_table.c.organization_id == self._organization_id)
            .where(runs_table.c.id == run_id)
            .values(state="not_valid", invalidated_reason=reason, invalidated_at=at)
        )

    def record_signal(
        self,
        run_id: str,
        *,
        last_signal_at: datetime,
        state: str | None = None,
        ended_at: datetime | None = None,
    ) -> None:
        """Advance last_signal_at (never backwards) and update state unless not_valid."""
        values: dict[str, Any] = {
            "last_signal_at": func.greatest(runs_table.c.last_signal_at, last_signal_at)
        }
        if state is not None:
            values["state"] = case(
                (runs_table.c.state == "not_valid", runs_table.c.state),
                else_=state,
            )
        if ended_at is not None:
            values["ended_at"] = case(
                (runs_table.c.state == "not_valid", runs_table.c.ended_at),
                else_=ended_at,
            )
        self._connection.execute(
            update(runs_table)
            .where(runs_table.c.organization_id == self._organization_id)
            .where(runs_table.c.id == run_id)
            .values(**values)
        )

    def valid_runs_in_group(
        self, project_id: str, experiment_id: str | None, ticket_id: str | None
    ) -> list[str]:
        """Return IDs of non-invalid runs in the same experiment (or ticket if no experiment)."""
        query = (
            select(runs_table.c.id)
            .where(runs_table.c.organization_id == self._organization_id)
            .where(runs_table.c.project_id == project_id)
            .where(runs_table.c.state != "not_valid")
        )
        if experiment_id is not None:
            query = query.where(runs_table.c.experiment_id == experiment_id)
        elif ticket_id is not None:
            query = query.where(runs_table.c.ticket_id == ticket_id)
        else:
            return []
        return [str(row[0]) for row in self._connection.execute(query).all()]

    def list_quiet(
        self, project_ids: Collection[str], silent_since: datetime
    ) -> Sequence[Row[tuple[Any, ...]]]:
        """Return the running runs of these projects whose last signal is older than this."""
        return self._connection.execute(
            select(runs_table)
            .where(runs_table.c.organization_id == self._organization_id)
            .where(is_one_of(runs_table.c.project_id, project_ids))
            .where(runs_table.c.state == RunState.RUNNING.value)
            .where(runs_table.c.last_signal_at < silent_since)
            .order_by(runs_table.c.last_signal_at)
        ).all()

    def import_fingerprints(self, project_id: str) -> set[str]:
        """Return what identifies the runs that came from table files."""
        fingerprint = runs_table.c.environment["import_fingerprint"].astext
        return set(
            self._connection.scalars(
                select(fingerprint)
                .where(runs_table.c.organization_id == self._organization_id)
                .where(runs_table.c.project_id == project_id)
                .where(fingerprint.is_not(None))
            )
        )

    def last_recount(self, run_id: str) -> dict[str, Any] | None:
        """Return what the last recount of this run found."""
        found = self._connection.scalar(
            select(runs_table.c.recount)
            .where(runs_table.c.organization_id == self._organization_id)
            .where(runs_table.c.id == run_id)
        )
        return dict(found) if isinstance(found, dict) else None

    def save_recount(self, run_id: str, recount: dict[str, Any]) -> None:
        """Save what a recount of this run found."""
        self._connection.execute(
            update(runs_table)
            .where(runs_table.c.organization_id == self._organization_id)
            .where(runs_table.c.id == run_id)
            .values(recount=recount)
        )

    def _own(self, rows: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
        return [{"organization_id": self._organization_id, **row} for row in rows]

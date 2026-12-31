"""Finds the ticket or experiment that a script names, and whether its project takes runs."""

from dataclasses import dataclass

from sqlalchemy import Connection, and_, func, or_, select

from research_bridge_server.database.tables.experiments import experiments_table
from research_bridge_server.database.tables.links import links_table
from research_bridge_server.database.tables.projects import projects_table
from research_bridge_server.database.tables.tickets import tickets_table
from research_bridge_server.projects.models import ProjectState

_MOST_DIGITS = 9  # A ticket number is a 32-bit integer.


@dataclass(frozen=True, slots=True)
class Target:
    """Where a new run belongs."""

    project_id: str
    ticket_id: str | None
    experiment_id: str | None


class TargetRepository:
    """Reads tickets, experiments and projects of one organization."""

    def __init__(self, connection: Connection, organization_id: str) -> None:
        self._connection = connection
        self._organization_id = organization_id

    def find(self, name: str) -> Target | None:
        """Find a ticket by its key, such as LDM-13, or a ticket or experiment by its ID."""
        ticket = self._find_ticket(name)
        if ticket is not None:
            project_id, ticket_id = ticket
            return Target(project_id, ticket_id, self._experiment_of(project_id, ticket_id))
        row = self._connection.execute(
            select(experiments_table.c.project_id, experiments_table.c.id)
            .where(experiments_table.c.organization_id == self._organization_id)
            .where(experiments_table.c.id == name)
        ).first()
        return Target(str(row.project_id), None, str(row.id)) if row is not None else None

    def lock_if_active(self, project_id: str) -> bool:
        """Lock the project until the transaction ends. False if it takes no runs.

        The lock keeps two new runs from getting the same number.
        """
        state = self._connection.scalar(
            select(projects_table.c.state)
            .where(projects_table.c.organization_id == self._organization_id)
            .where(projects_table.c.id == project_id)
            .with_for_update()
        )
        return bool(state == ProjectState.ACTIVE.value)

    def _find_ticket(self, target: str) -> tuple[str, str] | None:
        by_id = self._connection.execute(
            select(tickets_table.c.project_id, tickets_table.c.id)
            .where(tickets_table.c.organization_id == self._organization_id)
            .where(tickets_table.c.id == target)
        ).first()
        if by_id is not None:
            return str(by_id.project_id), str(by_id.id)
        if "-" not in target:
            return None
        short_name, num_text = target.rsplit("-", 1)
        if not num_text.isdecimal() or len(num_text) > _MOST_DIGITS:
            return None
        found = self._connection.execute(
            select(tickets_table.c.project_id, tickets_table.c.id)
            .join(
                projects_table,
                and_(
                    projects_table.c.id == tickets_table.c.project_id,
                    projects_table.c.organization_id == tickets_table.c.organization_id,
                ),
            )
            .where(tickets_table.c.organization_id == self._organization_id)
            .where(func.upper(projects_table.c.short_name) == short_name.upper())
            .where(tickets_table.c.number == int(num_text))
        ).first()
        return (str(found.project_id), str(found.id)) if found is not None else None

    def _experiment_of(self, project_id: str, ticket_id: str) -> str | None:
        """Find an experiment linked to this ticket (in either direction)."""
        row = self._connection.execute(
            select(
                links_table.c.from_kind,
                links_table.c.from_id,
                links_table.c.to_kind,
                links_table.c.to_id,
            )
            .where(links_table.c.organization_id == self._organization_id)
            .where(links_table.c.project_id == project_id)
            .where(
                or_(
                    and_(
                        links_table.c.from_kind == "ticket",
                        links_table.c.from_id == ticket_id,
                        links_table.c.to_kind == "experiment",
                    ),
                    and_(
                        links_table.c.from_kind == "experiment",
                        links_table.c.to_kind == "ticket",
                        links_table.c.to_id == ticket_id,
                    ),
                )
            )
            .limit(1)
        ).first()
        if row is None:
            return None
        if row.from_kind == "experiment":
            return str(row.from_id)
        return str(row.to_id)

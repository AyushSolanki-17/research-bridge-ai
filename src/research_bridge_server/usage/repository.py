"""Reads and writes usage reports for one organization."""

from datetime import datetime
from typing import Any

from sqlalchemy import Connection, Row, insert, select

from research_bridge_server.database.tables.usage import usage_reports_table
from research_bridge_server.usage.models import BillingKind, UsageReport


class UsageRepository:
    """Repository of usage reports for one organization."""

    def __init__(self, connection: Connection, organization_id: str) -> None:
        self._conn = connection
        self._org = organization_id

    def add(self, report: UsageReport) -> None:
        """Save a new usage report."""
        self._conn.execute(
            insert(usage_reports_table).values(
                id=report.id,
                organization_id=self._org,
                project_id=report.project_id,
                ticket_id=report.ticket_id,
                agent_name=report.agent_name,
                agent_model=report.agent_model,
                billing_kind=report.billing_kind.value,
                minutes=report.minutes,
                tokens_in=report.tokens_in,
                tokens_out=report.tokens_out,
                cost_amount=report.cost_amount,
                cost_currency=report.cost_currency,
                reported_at=report.reported_at,
            )
        )

    def list_for_ticket(self, ticket_id: str) -> list[UsageReport]:
        """Return all usage reports for one ticket."""
        rows = self._conn.execute(
            select(usage_reports_table)
            .where(usage_reports_table.c.organization_id == self._org)
            .where(usage_reports_table.c.ticket_id == ticket_id)
            .order_by(usage_reports_table.c.reported_at)
        ).all()
        return [_to_report(row) for row in rows]

    def list_for_project(
        self, project_id: str, *, start: datetime | None = None, end: datetime | None = None
    ) -> list[UsageReport]:
        """Return usage reports for a project inside an optional time range."""
        query = (
            select(usage_reports_table)
            .where(usage_reports_table.c.organization_id == self._org)
            .where(usage_reports_table.c.project_id == project_id)
        )
        if start is not None:
            query = query.where(usage_reports_table.c.reported_at >= start)
        if end is not None:
            query = query.where(usage_reports_table.c.reported_at <= end)
        rows = self._conn.execute(query.order_by(usage_reports_table.c.reported_at)).all()
        return [_to_report(row) for row in rows]


def _to_report(row: Row[tuple[Any, ...]]) -> UsageReport:
    return UsageReport(
        id=row.id,
        project_id=row.project_id,
        ticket_id=row.ticket_id,
        agent_name=row.agent_name,
        agent_model=row.agent_model,
        billing_kind=BillingKind(row.billing_kind),
        minutes=row.minutes,
        tokens_in=row.tokens_in,
        tokens_out=row.tokens_out,
        cost_amount=row.cost_amount,
        cost_currency=row.cost_currency,
        reported_at=row.reported_at,
    )

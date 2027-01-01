"""Business rules for ticket and project usage summaries."""

import math
from collections import defaultdict
from datetime import datetime
from uuid import uuid4

from sqlalchemy import Connection

from research_bridge_server.core.exceptions import InvalidInputError
from research_bridge_server.core.identity import Person
from research_bridge_server.projects.service import ProjectService
from research_bridge_server.tickets.service import TicketService
from research_bridge_server.usage.models import (
    BillingKind,
    UsageReport,
    UsageSummary,
    summarize_usage,
)
from research_bridge_server.usage.repository import UsageRepository
from research_bridge_server.usage.schemas import RecordUsageRequest

_VALID_GROUPS = frozenset({"ticket", "agent", "model"})


class UsageService:
    """Records and aggregates optional usage reports for one organization."""

    def __init__(
        self,
        connection: Connection,
        person: Person,
        now: datetime,
        projects: ProjectService,
        tickets: TicketService,
    ) -> None:
        self._now = now
        self._projects = projects
        self._tickets = tickets
        self._repo = UsageRepository(connection, person.organization_id)

    def record(self, ticket_id: str, request: RecordUsageRequest) -> UsageReport:
        """Save an optional usage report for a ticket."""
        ticket = self._tickets.find(ticket_id).ticket
        minutes = request.get("minutes")
        tokens_in = request.get("tokens_in")
        tokens_out = request.get("tokens_out")
        cost_amount = request.get("cost_amount")
        cost_currency = (request.get("cost_currency") or "").strip().upper() or None
        _check_non_negative(minutes, "minutes")
        _check_non_negative(cost_amount, "cost_amount")
        if tokens_in is not None and tokens_in < 0:
            raise InvalidInputError("tokens_in cannot be negative.")
        if tokens_out is not None and tokens_out < 0:
            raise InvalidInputError("tokens_out cannot be negative.")
        billing = request.get("billing_kind", BillingKind.UNKNOWN)
        # Subscription usage is never converted into money.
        if billing is BillingKind.SUBSCRIPTION:
            cost_amount = None
            cost_currency = None
        if cost_currency is not None and not (
            len(cost_currency.strip()) == _CURRENCY_LETTERS and cost_currency.strip().isalpha()
        ):
            raise InvalidInputError("cost_currency is a code of three letters, such as USD.")
        report = UsageReport(
            id=str(uuid4()),
            project_id=ticket.project_id,
            ticket_id=ticket.id,
            agent_name=(request.get("agent_name") or "").strip(),
            agent_model=(request.get("agent_model") or "").strip(),
            billing_kind=billing,
            minutes=minutes,
            tokens_in=tokens_in,
            tokens_out=tokens_out,
            cost_amount=cost_amount,
            cost_currency=cost_currency,
            reported_at=self._now,
        )
        self._repo.add(report)
        return report

    def for_ticket(self, ticket_id: str) -> tuple[UsageSummary, list[UsageReport]]:
        """Return summary and raw entries for one ticket."""
        self._tickets.find(ticket_id)
        entries = self._repo.list_for_ticket(ticket_id)
        return summarize_usage(entries), entries

    def for_project(
        self,
        project_id: str,
        *,
        by: str = "ticket",
        start: datetime | None = None,
        end: datetime | None = None,
    ) -> tuple[UsageSummary, dict[str, UsageSummary]]:
        """Return overall and grouped usage summaries for a project."""
        if by not in _VALID_GROUPS:
            raise InvalidInputError("Group by must be 'ticket', 'agent' or 'model'.")
        self._projects.find(project_id)
        entries = self._repo.list_for_project(project_id, start=start, end=end)
        grouped: dict[str, list[UsageReport]] = defaultdict(list)
        for entry in entries:
            key = _group_key(entry, by)
            grouped[key].append(entry)
        return summarize_usage(entries), {
            key: summarize_usage(items) for key, items in sorted(grouped.items())
        }


def _group_key(entry: UsageReport, by: str) -> str:
    if by == "agent":
        return entry.agent_name or "unknown"
    if by == "model":
        return entry.agent_model or "unknown"
    return entry.ticket_id


_MAX_REASONABLE_VALUE = 1e12
_CURRENCY_LETTERS = 3


def _check_non_negative(value: float | None, name: str) -> None:
    if value is not None and (
        not math.isfinite(value) or value < 0 or value > _MAX_REASONABLE_VALUE
    ):
        raise InvalidInputError(f"{name} must be a non-negative finite number.")

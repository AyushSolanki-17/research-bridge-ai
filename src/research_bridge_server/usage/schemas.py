"""Requests and responses for usage reporting."""

from datetime import datetime
from typing import NotRequired, TypedDict

from pydantic import BaseModel, with_config

from research_bridge_server.core.schemas import STRICT
from research_bridge_server.usage.models import BillingKind, UsageReport, UsageSummary


@with_config(STRICT)
class RecordUsageRequest(TypedDict):
    """Optional time, tokens and cost reported for a ticket."""

    agent_name: NotRequired[str]
    agent_model: NotRequired[str]
    billing_kind: NotRequired[BillingKind]
    minutes: NotRequired[float | None]
    tokens_in: NotRequired[int | None]
    tokens_out: NotRequired[int | None]
    cost_amount: NotRequired[float | None]
    cost_currency: NotRequired[str | None]


class UsageReportResponse(BaseModel):
    """One reported usage entry."""

    id: str
    ticket_id: str
    agent_name: str
    agent_model: str
    billing_kind: BillingKind
    minutes: float | None
    tokens_in: int | None
    tokens_out: int | None
    cost_amount: float | None
    cost_currency: str | None
    reported_at: datetime

    @classmethod
    def of(cls, entry: UsageReport) -> "UsageReportResponse":
        """Build from domain model."""
        return cls(
            id=entry.id,
            ticket_id=entry.ticket_id,
            agent_name=entry.agent_name,
            agent_model=entry.agent_model,
            billing_kind=entry.billing_kind,
            minutes=entry.minutes,
            tokens_in=entry.tokens_in,
            tokens_out=entry.tokens_out,
            cost_amount=entry.cost_amount,
            cost_currency=entry.cost_currency,
            reported_at=entry.reported_at,
        )


class UsageSummaryResponse(BaseModel):
    """Aggregated usage totals with explicit completeness."""

    report_count: int
    minutes: float | None
    tokens_in: int | None
    tokens_out: int | None
    costs_by_currency: dict[str, float]
    subscription_reports: int
    own_key_reports: int
    unknown_reports: int
    is_complete: bool
    label: str

    @classmethod
    def of(cls, summary: UsageSummary) -> "UsageSummaryResponse":
        """Build from domain model."""
        return cls(
            report_count=summary.report_count,
            minutes=summary.minutes,
            tokens_in=summary.tokens_in,
            tokens_out=summary.tokens_out,
            costs_by_currency=summary.costs_by_currency,
            subscription_reports=summary.subscription_reports,
            own_key_reports=summary.own_key_reports,
            unknown_reports=summary.unknown_reports,
            is_complete=summary.is_complete,
            label=summary.label,
        )


class TicketUsageResponse(BaseModel):
    """Summary and entries for one ticket."""

    ticket_id: str
    summary: UsageSummaryResponse
    entries: list[UsageReportResponse]


class ProjectUsageGroupResponse(BaseModel):
    """Grouped project usage summary."""

    group: str
    summary: UsageSummaryResponse


class ProjectUsageResponse(BaseModel):
    """Project-level usage summary grouped by ticket, agent or model."""

    project_id: str
    by: str
    summary: UsageSummaryResponse
    groups: list[ProjectUsageGroupResponse]

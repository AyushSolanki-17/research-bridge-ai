"""Domain models and aggregation rules for usage reports."""

from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from enum import StrEnum


class BillingKind(StrEnum):
    """How the agent run was paid for. Subscriptions are never turned into money."""

    SUBSCRIPTION = "subscription"
    OWN_KEY = "own_key"
    UNKNOWN = "unknown"


@dataclass(frozen=True, slots=True)
class UsageReport:
    """One reported slice of agent work. Any metric may be None (unknown, never zero)."""

    id: str
    project_id: str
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


@dataclass(frozen=True, slots=True)
class UsageSummary:
    """Aggregated totals keeping missing values explicit and currencies separate."""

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


def _empty_summary() -> UsageSummary:
    return UsageSummary(0, None, None, None, {}, 0, 0, 0, False, "nothing reported")


def summarize_usage(entries: Sequence[UsageReport]) -> UsageSummary:
    """Sum usage reports without turning missing values into zero or subscriptions into money."""
    if not entries:
        return _empty_summary()
    minutes_vals = [Decimal(str(e.minutes)) for e in entries if e.minutes is not None]
    in_vals = [e.tokens_in for e in entries if e.tokens_in is not None]
    out_vals = [e.tokens_out for e in entries if e.tokens_out is not None]
    costs: dict[str, Decimal] = defaultdict(Decimal)
    sub = own = unk = 0
    missing_any = False
    for entry in entries:
        missing_any = missing_any or (
            entry.minutes is None or entry.tokens_in is None or entry.tokens_out is None
        )
        if entry.billing_kind is BillingKind.SUBSCRIPTION:
            sub += 1
        elif entry.billing_kind is BillingKind.OWN_KEY:
            own += 1
            if entry.cost_amount is not None and entry.cost_currency:
                costs[entry.cost_currency.upper()] += Decimal(str(entry.cost_amount))
            else:
                missing_any = True
        else:
            unk += 1
            missing_any = True
    is_complete = not missing_any
    return UsageSummary(
        report_count=len(entries),
        minutes=float(sum(minutes_vals)) if minutes_vals else None,
        tokens_in=sum(in_vals) if in_vals else None,
        tokens_out=sum(out_vals) if out_vals else None,
        costs_by_currency={cur: float(total) for cur, total in sorted(costs.items())},
        subscription_reports=sub,
        own_key_reports=own,
        unknown_reports=unk,
        is_complete=is_complete,
        label="" if is_complete else "at least",
    )

"""Records optional usage metrics reported by an agent via report_result."""

from dataclasses import dataclass

from research_bridge_server.agent_tasks.access import TaskRecords
from research_bridge_server.core.exceptions import InvalidInputError
from research_bridge_server.mcp.tool_calls import ToolCall
from research_bridge_server.projects.service import ProjectService
from research_bridge_server.tickets.dependencies import build_ticket_services
from research_bridge_server.usage.models import BillingKind
from research_bridge_server.usage.service import UsageService


@dataclass(frozen=True, slots=True)
class ReportedUsage:
    """Optional usage fields sent with report_result."""

    minutes: float | None = None
    tokens_in: int | None = None
    tokens_out: int | None = None
    cost_amount: float | None = None
    cost_currency: str | None = None
    billing_kind: str = "unknown"

    def has_any(self) -> bool:
        """Return True if any usage field was provided."""
        return any(
            v is not None
            for v in (
                self.minutes,
                self.tokens_in,
                self.tokens_out,
                self.cost_amount,
                self.cost_currency,
            )
        )


_NUMBERS = ("minutes", "cost_amount")
_WHOLE_NUMBERS = ("tokens_in", "tokens_out")
_TEXTS = ("cost_currency", "billing_kind")


def parse_reported_usage(raw: dict[str, object]) -> ReportedUsage:
    """Read what an agent sent. Anything that would be lost is refused, never dropped."""
    unknown = sorted(set(raw) - {*_NUMBERS, *_WHOLE_NUMBERS, *_TEXTS})
    if unknown:
        raise InvalidInputError(f"Unknown usage field(s): {', '.join(unknown)}.")
    sent = {key: value for key, value in raw.items() if value is not None}
    for keys, wanted, label in (
        (_NUMBERS, (int, float), "a number"),
        (_WHOLE_NUMBERS, (int,), "a whole number"),
        (_TEXTS, (str,), "text"),
    ):
        for key in keys:
            value = sent.get(key)
            if value is not None and (isinstance(value, bool) or not isinstance(value, wanted)):
                raise InvalidInputError(f"usage.{key} must be {label}.")
    return ReportedUsage(**sent)  # type: ignore[arg-type]


def save_reported_usage(
    call: ToolCall, task_id: str, attempt_id: str, usage: ReportedUsage
) -> None:
    """Save optional usage metrics for a task attempt."""
    if not usage.has_any():
        return
    records = TaskRecords.of(call.connection, call.caller.person.organization_id)
    row = records.tasks.find(task_id)
    if row is None:
        return
    attempts = records.attempts.list_for_tasks([row.id])
    attempt = next((a for a in attempts if a.id == attempt_id), None)
    if attempt is None:
        return
    try:
        billing = BillingKind(usage.billing_kind)
    except ValueError as error:
        raise InvalidInputError(f"Unknown billing_kind '{usage.billing_kind}'.") from error
    projects = ProjectService(call.connection, call.caller.person, call.now)
    tickets = build_ticket_services(call.connection, call.caller.person, call.now, projects).tickets
    UsageService(call.connection, call.caller.person, call.now, projects, tickets).record(
        row.ticket_id,
        {
            "agent_name": attempt.agent_name,
            "agent_model": attempt.agent_model,
            "billing_kind": billing,
            "minutes": usage.minutes,
            "tokens_in": usage.tokens_in,
            "tokens_out": usage.tokens_out,
            "cost_amount": usage.cost_amount,
            "cost_currency": usage.cost_currency,
        },
    )

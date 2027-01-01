"""Web routes for time, tokens and cost reporting."""

from datetime import UTC, date, datetime, time
from typing import Annotated

from fastapi import APIRouter, Query, status

from research_bridge_server.usage.dependencies import Usage
from research_bridge_server.usage.schemas import (
    ProjectUsageGroupResponse,
    ProjectUsageResponse,
    RecordUsageRequest,
    TicketUsageResponse,
    UsageReportResponse,
    UsageSummaryResponse,
)

router = APIRouter(prefix="/api", tags=["usage"])


@router.post("/tickets/{ticket_id}/usage", status_code=status.HTTP_201_CREATED)
def record_ticket_usage(
    ticket_id: str, body: RecordUsageRequest, usage: Usage
) -> UsageReportResponse:
    """Record optional minutes, tokens and cost for a ticket."""
    return UsageReportResponse.of(usage.record(ticket_id, body))


@router.get("/tickets/{ticket_id}/usage")
def ticket_usage(ticket_id: str, usage: Usage) -> TicketUsageResponse:
    """Return usage summary and entries for one ticket."""
    summary, entries = usage.for_ticket(ticket_id)
    return TicketUsageResponse(
        ticket_id=ticket_id,
        summary=UsageSummaryResponse.of(summary),
        entries=[UsageReportResponse.of(item) for item in entries],
    )


@router.get("/projects/{project_id}/usage")
def project_usage(
    project_id: str,
    usage: Usage,
    by: str = "ticket",
    start: Annotated[datetime | None, Query(alias="from")] = None,
    end: Annotated[date | datetime | None, Query(alias="to")] = None,
) -> ProjectUsageResponse:
    """Return usage summary grouped by ticket, agent or model."""
    if end is not None and not isinstance(end, datetime):
        end = datetime.combine(end, time.max, tzinfo=UTC)
    summary, groups = usage.for_project(project_id, by=by, start=start, end=end)
    return ProjectUsageResponse(
        project_id=project_id,
        by=by,
        summary=UsageSummaryResponse.of(summary),
        groups=[
            ProjectUsageGroupResponse(group=name, summary=UsageSummaryResponse.of(item))
            for name, item in groups.items()
        ],
    )

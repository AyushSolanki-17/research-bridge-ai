"""Requests and responses of work summary."""

from datetime import date, datetime

from pydantic import BaseModel

from research_bridge_server.work_summary.service import (
    ItemKind,
)


class ProjectLinkRequest(BaseModel):
    """The project of an item."""

    id: str
    short_name: str
    name: str


class SummaryItemResponse(BaseModel):
    """One line. It opens the ticket, or the project when there is no ticket."""

    kind: ItemKind
    project: ProjectLinkRequest
    title: str
    text: str
    date: datetime | date
    ticket_id: str | None


class SummaryResponse(BaseModel):
    """The four lists of the summary."""

    needs_decision: list[SummaryItemResponse]
    blocked: list[SummaryItemResponse]
    due: list[SummaryItemResponse]
    recent: list[SummaryItemResponse]

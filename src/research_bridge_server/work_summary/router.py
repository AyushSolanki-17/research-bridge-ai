"""The web address of the summary of a person's work."""

from collections.abc import Sequence
from typing import Annotated

from fastapi import APIRouter, Depends

from research_bridge_server.agent_tasks.dependencies import TaskQueue
from research_bridge_server.claims.dependencies import Claims
from research_bridge_server.core.dependencies import CurrentTime
from research_bridge_server.projects.dependencies import Projects
from research_bridge_server.projects.models import Part
from research_bridge_server.runs.dependencies import Runs
from research_bridge_server.suggestions.dependencies import Suggestions
from research_bridge_server.tickets.dependencies import Tickets
from research_bridge_server.work_summary.schemas import (
    ProjectLinkRequest,
    SummaryItemResponse,
    SummaryResponse,
)
from research_bridge_server.work_summary.service import (
    SummaryItem,
    Waiting,
    WorkSummaryService,
)

router = APIRouter(prefix="/api/home", tags=["work summary"])


def waiting_for_person(
    projects: Projects,
    queue: TaskQueue,
    suggestions: Suggestions,
    claims: Claims,
    runs: Runs,
) -> Waiting:
    """Collect what agents, claims and runs have waiting."""
    all_projects = projects.list_all()
    in_research = [project.id for project in all_projects if Part.RESEARCH in project.parts]
    return Waiting(
        agent_questions=queue.list_open_questions(),
        suggestions=suggestions.list_pending(),
        flagged_claims=claims.list_flagged(in_research),
        quiet_runs=runs.list_quiet([project.id for project in all_projects]),
    )


type WaitingItems = Annotated[Waiting, Depends(waiting_for_person)]


@router.get("/decisions")
def list_decisions(
    projects: Projects, tickets: Tickets, waiting: WaitingItems, now: CurrentTime
) -> list[SummaryItemResponse]:
    """Everything waiting for this person, oldest first."""
    summary = WorkSummaryService(projects, tickets, now.date(), waiting).show()
    return _answers(summary.needs_decision)


@router.get("")
def show_summary(
    projects: Projects, tickets: Tickets, waiting: WaitingItems, now: CurrentTime
) -> SummaryResponse:
    """What needs a decision, is blocked, is due, and changed last."""
    summary = WorkSummaryService(projects, tickets, now.date(), waiting).show()
    return SummaryResponse(
        needs_decision=_answers(summary.needs_decision),
        blocked=_answers(summary.blocked),
        due=_answers(summary.due),
        recent=_answers(summary.recent),
    )


def _answers(items: Sequence[SummaryItem]) -> list[SummaryItemResponse]:
    return [
        SummaryItemResponse(
            kind=item.kind,
            project=ProjectLinkRequest(
                id=item.project.id, short_name=item.project.short_name, name=item.project.name
            ),
            title=item.title,
            text=item.text,
            date=item.date,
            ticket_id=item.ticket_id,
        )
        for item in items
    ]

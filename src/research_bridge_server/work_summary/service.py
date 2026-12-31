"""Collects what a person must see first, from projects and tickets."""

from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from enum import StrEnum
from typing import Protocol

from research_bridge_server.agent_tasks.models import OpenQuestionNotice
from research_bridge_server.change_history.models import RecentChange
from research_bridge_server.claims.models import Claim
from research_bridge_server.projects.models import Project
from research_bridge_server.projects.service import ProjectService
from research_bridge_server.runs.models import Run
from research_bridge_server.suggestions.models import Suggestion
from research_bridge_server.tickets.models import TicketNotice, TicketState
from research_bridge_server.tickets.service import TicketService

_DUE_WITHIN = timedelta(days=14)
_RECENT_CHANGES = 20


class ItemKind(StrEnum):
    """Why an item is shown."""

    REVIEW = "review"
    QUESTION = "question"
    SUGGESTION = "suggestion"
    FLAGGED_CLAIM = "flagged_claim"
    QUIET_RUN = "quiet_run"
    BLOCKED = "blocked"
    MILESTONE = "milestone"
    CHANGE = "change"


@dataclass(frozen=True, slots=True)
class SummaryItem:
    """One line of the summary. It opens its ticket, or its project without one."""

    kind: ItemKind
    project: Project
    title: str
    text: str
    date: date | datetime
    ticket_id: str | None = None


@dataclass(frozen=True, slots=True)
class WorkSummary:
    """The four lists that show where a person is needed."""

    needs_decision: Sequence[SummaryItem]
    blocked: Sequence[SummaryItem]
    due: Sequence[SummaryItem]
    recent: Sequence[SummaryItem]


@dataclass(frozen=True, slots=True)
class Waiting:
    """What other areas say is waiting for the person."""

    agent_questions: Sequence[OpenQuestionNotice] = ()
    suggestions: Sequence[Suggestion] = ()
    flagged_claims: Sequence[Claim] = ()
    quiet_runs: Sequence[Run] = ()


class WorkSummaryService:
    """What needs one person now."""

    def __init__(
        self,
        projects: ProjectService,
        tickets: TicketService,
        today: date,
        waiting: Waiting | None = None,
    ) -> None:
        self._projects = projects
        self._tickets = tickets
        self._today = today
        self._waiting = waiting or Waiting()

    def show(self) -> WorkSummary:
        """Return what waits for the person, across every project. The oldest comes first."""
        projects = {project.id: project for project in self._projects.list_all()}
        notices = self._tickets.list_notices()
        blocked = [(notice.block, notice) for notice in notices if notice.block]
        blocked.sort(key=lambda entry: entry[0].since)
        needs_decision = [
            *_items_to_review(projects, notices),
            *_waiting_items(projects, self._waiting),
        ]
        return WorkSummary(
            needs_decision=sorted(needs_decision, key=lambda item: item.date),
            blocked=[
                _ticket_item(ItemKind.BLOCKED, projects, notice, block.note, block.since)
                for block, notice in blocked
            ],
            due=self._due(projects.values()),
            recent=[
                _ticket_item(ItemKind.CHANGE, projects, change, change.text, change.at)
                for change in self._tickets.list_recent_changes(_RECENT_CHANGES)
            ],
        )

    def _due(self, projects: Iterable[Project]) -> Sequence[SummaryItem]:
        """Unfinished milestones that are overdue or due soon, earliest first."""
        last_day = self._today + _DUE_WITHIN
        due = [
            (milestone.due_on, milestone.name, project)
            for project in projects
            for milestone in project.deadlines
            if milestone.due_on and milestone.due_on <= last_day
        ]
        due.sort(key=lambda entry: entry[:2])
        return [
            SummaryItem(ItemKind.MILESTONE, project, name, self._describe_deadline(due_on), due_on)
            for due_on, name, project in due
        ]

    def _describe_deadline(self, due_on: date) -> str:
        days = (due_on - self._today).days
        if days == 0:
            return "Due today"
        length = "1 day" if abs(days) == 1 else f"{abs(days)} days"
        return f"Due in {length}" if days > 0 else f"Overdue by {length}"


def _items_to_review(
    projects: Mapping[str, Project], notices: Sequence[TicketNotice]
) -> list[SummaryItem]:
    return [
        _ticket_item(ItemKind.REVIEW, projects, notice, "Ready for your review", notice.state_since)
        for notice in notices
        if notice.state is TicketState.REVIEW
    ]


class _InProject(Protocol):
    @property
    def project_id(self) -> str: ...


def _waiting_items(projects: Mapping[str, Project], waiting: Waiting) -> list[SummaryItem]:
    """Return what other areas have waiting."""
    return [
        *_show_each(projects, _question_item, waiting.agent_questions),
        *_show_each(projects, _suggestion_item, waiting.suggestions),
        *_show_each(projects, _flagged_claim_item, waiting.flagged_claims),
        *_show_each(projects, _quiet_run_item, waiting.quiet_runs),
    ]


def _show_each[T: _InProject](
    projects: Mapping[str, Project],
    show: Callable[[Mapping[str, Project], T], SummaryItem],
    records: Sequence[T],
) -> list[SummaryItem]:
    """Show the records of active projects. The others are archived or deleted."""
    return [show(projects, record) for record in records if record.project_id in projects]


def _ticket_item(
    kind: ItemKind,
    projects: Mapping[str, Project],
    ticket: TicketNotice | RecentChange,
    text: str,
    since: datetime,
) -> SummaryItem:
    project = projects[ticket.project_id]
    title = f"{project.short_name}-{ticket.number} {ticket.title}"
    return SummaryItem(kind, project, title, text, since, ticket.id)


def _question_item(projects: Mapping[str, Project], question: OpenQuestionNotice) -> SummaryItem:
    project = projects[question.project_id]
    title = f"{project.short_name}-{question.ticket_number} {question.ticket_title}"
    return SummaryItem(
        ItemKind.QUESTION, project, title, question.question, question.asked_at, question.ticket_id
    )


def _suggestion_item(projects: Mapping[str, Project], suggestion: Suggestion) -> SummaryItem:
    project = projects[suggestion.project_id]
    title = f"Suggested {suggestion.kind.value}"
    return SummaryItem(ItemKind.SUGGESTION, project, title, suggestion.text, suggestion.created_at)


def _flagged_claim_item(projects: Mapping[str, Project], claim: Claim) -> SummaryItem:
    project = projects[claim.project_id]
    reasons = ", ".join(flag.value.replace("_", " ") for flag in claim.flags)
    return SummaryItem(ItemKind.FLAGGED_CLAIM, project, claim.text, reasons, claim.created_at)


def _quiet_run_item(projects: Mapping[str, Project], run: Run) -> SummaryItem:
    return SummaryItem(
        ItemKind.QUIET_RUN,
        projects[run.project_id],
        f"Run {run.number}",
        "No news from this run for more than 10 minutes.",
        run.last_signal_at,
        run.ticket,
    )

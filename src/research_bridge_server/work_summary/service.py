"""Collects what a person must see first, from projects and tickets."""

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from enum import StrEnum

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
class HomeItem:
    """One line of the home page. It opens its ticket, or its project without one."""

    kind: ItemKind
    project: Project
    title: str
    text: str
    date: date | datetime
    ticket_id: str | None = None


@dataclass(frozen=True, slots=True)
class Home:
    """The four lists of the home page."""

    needs_decision: Sequence[HomeItem]
    blocked: Sequence[HomeItem]
    due: Sequence[HomeItem]
    recent: Sequence[HomeItem]


@dataclass(frozen=True, slots=True)
class Waiting:
    """What other areas say is waiting for the person."""

    agent_questions: Sequence[OpenQuestionNotice] = ()
    suggestions: Sequence[Suggestion] = ()
    flagged_claims: Sequence[tuple[Claim, datetime]] = ()
    quiet_runs: Sequence[Run] = ()


class HomeService:
    """The home page of one person."""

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

    def show(self) -> Home:
        """Return what waits for the person, across every project. The oldest comes first."""
        projects = {project.id: project for project in self._projects.list_all()}
        notices = self._tickets.list_notices()
        in_review = [notice for notice in notices if notice.state is TicketState.REVIEW]
        in_review.sort(key=lambda notice: notice.state_since)
        blocked = [(notice.block, notice) for notice in notices if notice.block]
        blocked.sort(key=lambda entry: entry[0].since)
        needs_decision = [
            _ticket_item(
                ItemKind.REVIEW, projects, notice, "Ready for your review", notice.state_since
            )
            for notice in in_review
        ]
        needs_decision.extend(
            _question_item(projects, question)
            for question in self._waiting.agent_questions
            if question.project_id in projects
        )
        needs_decision.extend(
            _suggestion_item(projects, suggestion)
            for suggestion in self._waiting.suggestions
            if suggestion.project_id in projects
        )
        needs_decision.extend(
            _flagged_claim_item(projects, claim, flagged_at)
            for claim, flagged_at in self._waiting.flagged_claims
            if claim.project_id in projects
        )
        needs_decision.extend(
            _quiet_run_item(projects, run)
            for run in self._waiting.quiet_runs
            if run.project_id in projects
        )
        needs_decision.sort(key=lambda item: item.date)
        return Home(
            needs_decision=needs_decision,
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

    def _due(self, projects: Iterable[Project]) -> Sequence[HomeItem]:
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
            HomeItem(ItemKind.MILESTONE, project, name, self._describe_deadline(due_on), due_on)
            for due_on, name, project in due
        ]

    def _describe_deadline(self, due_on: date) -> str:
        days = (due_on - self._today).days
        if days == 0:
            return "Due today"
        length = "1 day" if abs(days) == 1 else f"{abs(days)} days"
        return f"Due in {length}" if days > 0 else f"Overdue by {length}"


def _ticket_item(
    kind: ItemKind,
    projects: Mapping[str, Project],
    ticket: TicketNotice | RecentChange,
    text: str,
    since: datetime,
) -> HomeItem:
    project = projects[ticket.project_id]
    title = f"{project.short_name}-{ticket.number} {ticket.title}"
    return HomeItem(kind, project, title, text, since, ticket.id)


def _question_item(projects: Mapping[str, Project], question: OpenQuestionNotice) -> HomeItem:
    project = projects[question.project_id]
    title = f"{project.short_name}-{question.ticket_number} {question.ticket_title}"
    return HomeItem(
        ItemKind.QUESTION, project, title, question.question, question.asked_at, question.ticket_id
    )


def _suggestion_item(projects: Mapping[str, Project], suggestion: Suggestion) -> HomeItem:
    project = projects[suggestion.project_id]
    title = f"Suggested {suggestion.kind.value}"
    return HomeItem(ItemKind.SUGGESTION, project, title, suggestion.text, suggestion.created_at)


def _flagged_claim_item(
    projects: Mapping[str, Project], claim: Claim, flagged_at: datetime
) -> HomeItem:
    project = projects[claim.project_id]
    reasons = ", ".join(flag.value.replace("_", " ") for flag in claim.flags)
    return HomeItem(ItemKind.FLAGGED_CLAIM, project, claim.text, reasons, flagged_at)


def _quiet_run_item(projects: Mapping[str, Project], run: Run) -> HomeItem:
    return HomeItem(
        ItemKind.QUIET_RUN,
        projects[run.project_id],
        f"Run {run.number}",
        "No news from this run for more than 10 minutes.",
        run.last_signal_at,
        run.ticket,
    )

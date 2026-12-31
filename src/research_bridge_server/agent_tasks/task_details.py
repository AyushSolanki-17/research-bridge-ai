"""Puts tasks together with their tickets, questions and attempts."""

from collections import defaultdict
from collections.abc import Iterable, Sequence
from datetime import datetime

from research_bridge_server.agent_tasks.access import TaskRecords
from research_bridge_server.agent_tasks.models import (
    AgentAttempt,
    AgentQuestion,
    AgentTask,
    AgentTaskRow,
    TaskTicketSummary,
    effective_task_state,
)
from research_bridge_server.projects.exceptions import ProjectNotFound
from research_bridge_server.projects.models import Project, ProjectState
from research_bridge_server.projects.service import ProjectService
from research_bridge_server.tickets.models import Ticket
from research_bridge_server.tickets.service import TicketFilter, TicketService


class TaskDetails:
    """Reads what belongs to tasks. A list costs a fixed number of queries for each project."""

    def __init__(
        self,
        records: TaskRecords,
        projects: ProjectService,
        tickets: TicketService,
        now: datetime,
    ) -> None:
        self._records = records
        self._projects = projects
        self._tickets = tickets
        self._now = now

    def of(self, row: AgentTaskRow) -> AgentTask:
        """Return one task. Raises PartTurnedOff if its ticket is hidden."""
        ticket = self._tickets.find(row.ticket_id).ticket
        summary = summarize(self._projects.find(row.project_id), ticket)
        return self._build([row], {ticket.id: summary})[0]

    def of_shown(self, rows: Sequence[AgentTaskRow]) -> list[AgentTask]:
        """Return the tasks whose tickets can be seen now, in the same order."""
        summaries = self.shown_tickets({row.project_id for row in rows})
        return self._build([row for row in rows if row.ticket_id in summaries], summaries)

    def of_new(
        self, project: Project, tickets: Iterable[Ticket], rows: Sequence[AgentTaskRow]
    ) -> list[AgentTask]:
        """Return tasks that were just queued for these tickets."""
        return self._build(rows, {ticket.id: summarize(project, ticket) for ticket in tickets})

    def shown_tickets(self, project_ids: Iterable[str]) -> dict[str, TaskTicketSummary]:
        """Return the tickets that can be seen in these projects, by ID."""
        shown: dict[str, TaskTicketSummary] = {}
        for project_id in project_ids:
            try:
                project = self._projects.find(project_id)
            except ProjectNotFound:
                continue
            if project.state is not ProjectState.DELETED:
                for found in self._tickets.find_all(project_id, TicketFilter()):
                    shown[found.ticket.id] = summarize(project, found.ticket)
        return shown

    def _build(
        self, rows: Sequence[AgentTaskRow], tickets: dict[str, TaskTicketSummary]
    ) -> list[AgentTask]:
        questions: dict[str, list[AgentQuestion]] = defaultdict(list)
        attempts: dict[str, list[AgentAttempt]] = defaultdict(list)
        ids = [row.id for row in rows]
        for question in self._records.questions.list_for_tasks(ids):
            questions[question.task_id].append(question)
        for attempt in self._records.attempts.list_for_tasks(ids):
            attempts[attempt.task_id].append(attempt)
        return [
            AgentTask(
                id=row.id,
                ticket=tickets[row.ticket_id],
                state=effective_task_state(row.state, row.last_seen_at, self._now),
                repository=row.repository,
                branch=row.branch,
                for_agent=row.for_agent,
                attachments=row.attachments,
                limits=row.limits,
                agent=row.agent_name,
                model=row.agent_model,
                computer=row.agent_computer,
                last_word=row.last_word,
                last_seen_at=row.last_seen_at,
                questions=tuple(questions[row.id]),
                attempts=tuple(attempts[row.id]),
                changed_files=row.changed_files,
                file_warnings=row.file_warnings,
            )
            for row in rows
        ]


def summarize(project: Project, ticket: Ticket) -> TaskTicketSummary:
    """Return what a task shows of its ticket."""
    return TaskTicketSummary(
        id=ticket.id,
        project_id=project.id,
        project_short_name=project.short_name,
        project_name=project.name,
        number=ticket.number,
        key=f"{project.short_name}-{ticket.number}",
        title=ticket.title,
        state=ticket.state.value,
        priority=ticket.priority.value,
    )

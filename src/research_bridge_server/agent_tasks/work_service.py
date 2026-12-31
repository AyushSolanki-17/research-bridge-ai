"""What an agent can do with a task that it takes."""

from collections.abc import Mapping, Sequence
from datetime import datetime
from uuid import uuid4

from research_bridge_server.agent_connections.models import AgentCaller
from research_bridge_server.agent_tasks.access import TaskAccess, TaskRecords
from research_bridge_server.agent_tasks.changed_files import note_changed_files
from research_bridge_server.agent_tasks.exceptions import TaskAlreadyTaken, TaskRefused
from research_bridge_server.agent_tasks.input_rules import (
    check_items,
    check_names,
    check_text,
    validate_report,
)
from research_bridge_server.agent_tasks.models import (
    MAX_COMMITS,
    MAX_TEXT_LENGTH,
    NOT_HELD,
    WAITING_STATES,
    AgentActivity,
    AgentAttempt,
    AgentQuestion,
    AgentTaskRow,
    AttemptStatus,
    TaskState,
    WorkReport,
)
from research_bridge_server.agent_tasks.task_briefing import TaskBriefing, answer_entry
from research_bridge_server.comments.service import CommentService
from research_bridge_server.core.exceptions import InvalidInputError
from research_bridge_server.tickets.dependencies import TicketServices
from research_bridge_server.tickets.exceptions import MoveRefused
from research_bridge_server.tickets.models import TicketState


class AgentWorkService:
    """The work of one calling agent, inside one transaction.

    Every change needs the attempt that holds the task, so an agent whose task was taken back
    cannot write over the work of the next one.
    """

    def __init__(
        self,
        records: TaskRecords,
        access: TaskAccess,
        ticket_services: TicketServices,
        comments: CommentService,
        caller: AgentCaller,
        now: datetime,
    ) -> None:
        self._records = records
        self._access = access
        self._tickets = ticket_services.tickets
        self._progress = ticket_services.progress
        self._briefing = TaskBriefing(records, ticket_services.tickets, comments)
        self._caller = caller
        self._now = now

    def take(
        self, task_id: str, *, agent: str, model: str, computer: str = ""
    ) -> dict[str, object]:
        """Claim a waiting task for an agent and its exact model.

        Raises AgentTaskNotFound, TaskAlreadyTaken, TaskRefused or InvalidInputError.
        """
        agent, model, computer = agent.strip(), model.strip(), computer.strip()
        check_names(agent, model, computer)
        row = self._access.lock(task_id)
        if row.state not in WAITING_STATES:
            raise TaskAlreadyTaken(
                f"This task cannot be taken because it is currently '{row.state.value}' "
                f"(held by {row.agent_name or 'another agent'}). Pick a queued task instead."
            )
        self._require_meant_for(row, agent)
        self._start_ticket(row.ticket_id)
        word = f"Taken by {agent} ({model})."
        self._records.tasks.update(
            row.id,
            state=TaskState.TAKEN,
            agent_name=agent,
            agent_model=model,
            agent_computer=computer,
            connection_id=self._caller.connection_id,
            last_seen_at=self._now,
            last_word=word,
        )
        taken = self._access.require(row.id)
        attempt_id = self._open_attempt(taken)
        self._record_activity(taken, attempt_id, "taken", word)
        found = self._tickets.find(row.ticket_id)
        return {
            "task_id": row.id,
            "ticket_key": found.graph.key(found.ticket),
            "title": found.ticket.title,
            "state": TaskState.TAKEN.value,
            "attempt_id": attempt_id,
            "answers": self._consume_answers(row.id),
        }

    def _open_attempt(self, row: AgentTaskRow) -> str:
        attempt = AgentAttempt(
            id=str(uuid4()),
            task_id=row.id,
            project_id=row.project_id,
            connection_id=row.connection_id,
            agent_name=row.agent_name or "",
            agent_model=row.agent_model or "",
            agent_computer=row.agent_computer or "",
            branch=row.branch,
            started_at=self._now,
            ended_at=None,
            summary="",
            status=AttemptStatus.ACTIVE,
        )
        self._records.attempts.add(attempt)
        return attempt.id

    def _require_meant_for(self, row: AgentTaskRow, agent_name: str) -> None:
        """Refuse a task that the person kept for another agent.

        With a token the connection's name counts, because an agent cannot choose it. Without
        one there is only the name that the agent gives.
        """
        if row.for_agent is None:
            return
        has_token = self._caller.connection_id is not None
        name = self._caller.person.name if has_token else agent_name
        if (name or "").strip().casefold() != row.for_agent.strip().casefold():
            raise TaskRefused(f"This task is for {row.for_agent}. Take another task.")

    def _start_ticket(self, ticket_id: str) -> None:
        ticket = self._tickets.find(ticket_id).ticket
        if ticket.block:
            raise TaskRefused("This ticket is blocked. Take another task.")
        if ticket.state is TicketState.TODO:
            try:
                self._progress.start_in_sprint(ticket.id, ticket.version)
            except MoveRefused as error:
                raise TaskRefused(str(error)) from error
        elif ticket.state is not TicketState.IN_PROGRESS:
            raise TaskRefused(
                f"This ticket is in {ticket.state.label}, so there is nothing to do on it."
            )

    def read(self, task_id: str, attempt_id: str | None = None) -> dict[str, object]:
        """Return only what the agent needs for this task, and name what was left out."""
        row = self._access.require(task_id)
        active = self._records.attempts.find_active(row.id)
        own_connection = self._caller.connection_id
        is_token_holder = own_connection is not None and row.connection_id == own_connection
        if active is None or not (is_token_holder or attempt_id == active.id):
            return self._briefing.write(row)
        self._records.tasks.update(row.id, last_seen_at=self._now)
        return {**self._briefing.write(row), "attempt_id": active.id}

    def add_progress(
        self,
        task_id: str,
        attempt_id: str,
        note: str,
        *,
        runs: Sequence[str] = (),
        changed_files: Sequence[str] = (),
        commits: Sequence[str] = (),
    ) -> dict[str, object]:
        """Record a short progress update from the agent holding the task."""
        cleaned = check_text(note, "Progress note", required=True)
        runs = check_items(runs, "runs")
        commits = check_items(commits, "commits")
        changed_files = check_items(changed_files, "changed_files")
        row = self._access.hold(task_id, attempt_id)
        self._check_commit_total(row.id, commits)
        if runs:
            self._records.attempts.append_runs(row.id, runs)
        if commits:
            self._records.attempts.append_commits(row.id, commits)
        warnings = note_changed_files(self._records.tasks, row, changed_files)
        self._records.tasks.update(row.id, last_word=cleaned, last_seen_at=self._now)
        self._record_activity(row, attempt_id, "progress", cleaned)
        return {
            "task_id": row.id,
            "state": row.state.value,
            "saved": True,
            "warnings": warnings,
            "answers": self._consume_answers(row.id),
        }

    def ask(self, task_id: str, attempt_id: str, question: str) -> dict[str, object]:
        """Pause the task with a question that waits for a person."""
        cleaned = check_text(question, "Question", required=True)
        row = self._access.hold(task_id, attempt_id)
        item = AgentQuestion(
            id=str(uuid4()),
            task_id=row.id,
            project_id=row.project_id,
            question=cleaned,
            answer=None,
            answered_by=None,
            answered_at=None,
            seen_by_agent_at=None,
            created_at=self._now,
        )
        self._records.questions.add(item)
        self._records.tasks.update(
            row.id,
            state=TaskState.ASKING,
            last_word=f"Question: {cleaned[:200]}",
            last_seen_at=self._now,
        )
        self._record_activity(row, attempt_id, "question", cleaned)
        return {
            "task_id": row.id,
            "question_id": item.id,
            "state": TaskState.ASKING.value,
            "answers": self._consume_answers(row.id),
        }

    def report(
        self,
        task_id: str,
        attempt_id: str,
        report: WorkReport,
        *,
        changed_files: Sequence[str] = (),
    ) -> dict[str, object]:
        """Finish the agent's attempt with a structured work report and move ticket to Review."""
        validated = validate_report(report)
        changed_files = check_items(changed_files, "changed_files")
        row = self._access.hold(task_id, attempt_id)
        self._check_commit_total(row.id, validated.commits)
        warnings = note_changed_files(self._records.tasks, row, changed_files)
        try:
            self._progress.submit_for_review(row.ticket_id)
        except MoveRefused as error:
            raise TaskRefused(str(error)) from error
        self._records.attempts.close_with_report(row.id, validated, self._now)
        self._records.tasks.update(
            row.id,
            state=TaskState.IN_REVIEW,
            last_word=validated.summary[:300],
            last_seen_at=self._now,
        )
        self._record_activity(row, attempt_id, "reported", validated.summary)
        return {
            "task_id": row.id,
            "state": TaskState.IN_REVIEW.value,
            "ticket_state": TicketState.REVIEW.value,
            "warnings": warnings,
            "answers": self._consume_answers(row.id),
        }

    def give_back(self, task_id: str, attempt_id: str, reason: str = "") -> dict[str, object]:
        """Return a taken task to the queue so another agent can take it."""
        note = check_text(reason, "Reason") or "Returned to queue by agent."
        row = self._access.hold(task_id, attempt_id)
        self._records.attempts.close(row.id, AttemptStatus.GIVEN_BACK, self._now, summary=note)
        self._records.tasks.update(
            row.id,
            **NOT_HELD,
            last_word=note[:300],
            last_seen_at=self._now,
        )
        return {
            "task_id": row.id,
            "state": TaskState.QUEUED.value,
            "answers": self._consume_answers(row.id),
        }

    def _check_commit_total(self, task_id: str, new_commits: Sequence[str]) -> None:
        active = self._records.attempts.find_active(task_id)
        known = active.commits if active else ()
        if len(dict.fromkeys([*known, *new_commits])) > MAX_COMMITS:
            raise InvalidInputError(f"At most {MAX_COMMITS} commits may be listed for one attempt.")

    def _record_activity(
        self, row: AgentTaskRow, attempt_id: str | None, kind: str, text: str
    ) -> None:
        self._records.activity.add(
            AgentActivity(
                id=str(uuid4()),
                project_id=row.project_id,
                task_id=row.id,
                attempt_id=attempt_id,
                kind=kind,
                agent_name=row.agent_name or "",
                agent_model=row.agent_model or "",
                text=text[:MAX_TEXT_LENGTH],
                at=self._now,
            )
        )

    def _consume_answers(self, task_id: str) -> list[Mapping[str, object]]:
        return [
            answer_entry(q) for q in self._records.questions.mark_answers_seen(task_id, self._now)
        ]

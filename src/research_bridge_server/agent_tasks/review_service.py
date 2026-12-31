"""A person's decision on work that an agent finished."""

from datetime import datetime

from research_bridge_server.agent_tasks.access import TaskRecords
from research_bridge_server.agent_tasks.exceptions import TaskRefused
from research_bridge_server.agent_tasks.input_rules import check_text
from research_bridge_server.agent_tasks.models import (
    ACTIVE_STATES,
    NOT_HELD,
    WORKABLE_STATES,
    AgentTaskRow,
    AttemptStatus,
    CheckResult,
    TaskState,
)
from research_bridge_server.agent_tasks.queue_service import TaskQueueService
from research_bridge_server.comments.service import CommentService
from research_bridge_server.core.exceptions import InvalidInputError
from research_bridge_server.runs.service import RunService
from research_bridge_server.tickets.dependencies import TicketServices
from research_bridge_server.tickets.models import TicketState


class ReviewService:
    """Keeps a ticket and its agent task in step when a person decides."""

    def __init__(
        self,
        records: TaskRecords,
        queue: TaskQueueService,
        ticket_services: TicketServices,
        comments: CommentService,
        runs: RunService,
        now: datetime,
    ) -> None:
        self._records = records
        self._queue = queue
        self._tickets = ticket_services.tickets
        self._progress = ticket_services.progress
        self._comments = comments
        self._runs = runs
        self._now = now

    def review_ticket(
        self, ticket_id: str, *, decision: str, version: int, comment: str = ""
    ) -> dict[str, object]:
        """Let a person approve (Done) or send back (requeue) a ticket in Review."""
        if decision not in {"approve", "send_back"}:
            raise InvalidInputError("decision must be 'approve' or 'send_back'.")
        cleaned_comment = check_text(comment, "Comment", required=(decision == "send_back"))
        ticket = self._tickets.find(ticket_id).ticket
        ticket.require_version(version)
        if ticket.state is not TicketState.REVIEW:
            raise TaskRefused(
                f"Only a ticket in Review can be approved or sent back. This one is in "
                f"{ticket.state.label}."
            )
        target_state = TicketState.DONE if decision == "approve" else TicketState.IN_PROGRESS
        moved = self._progress.move(ticket_id, {"to": target_state, "version": version})
        if cleaned_comment:
            self._comments.add(ticket.project_id, ticket_id, cleaned_comment, decision)
        task_row = self._records.tasks.find_latest_for_ticket(ticket_id)
        warnings: list[str] = []
        new_task_state: str | None = None
        if task_row is not None:
            warnings = self._review_warnings(task_row.id)
            new_task_state = self._apply_review_to_task(task_row, decision, cleaned_comment)
        return {
            "ticket_id": moved.ticket.id,
            "ticket_state": moved.ticket.state.value,
            "version": moved.ticket.version,
            "task_state": new_task_state,
            "warnings": warnings,
        }

    def follow_ticket(self, ticket_id: str) -> None:
        """Keep the ticket's task in step after a person moved the ticket on the board."""
        row = self._records.tasks.find_latest_for_ticket(ticket_id)
        if row is None or row.state is TaskState.APPROVED:
            return
        state = self._tickets.find(ticket_id).ticket.state
        if state is TicketState.DONE:
            self._apply_review_to_task(row, "approve", "")
        elif row.state is TaskState.IN_REVIEW and state in WORKABLE_STATES:
            self._apply_review_to_task(row, "send_back", "Moved back on the board.")
        elif row.state in ACTIVE_STATES and state is TicketState.TODO:
            self._queue.take_back(row.id)

    def _review_warnings(self, task_id: str) -> list[str]:
        warnings: list[str] = []
        questions = self._records.questions.list_for_tasks([task_id])
        open_count = sum(1 for q in questions if q.answered_at is None)
        if open_count:
            warnings.append(f"{open_count} open agent question(s) are unanswered.")
        attempts = self._records.attempts.list_for_tasks([task_id])
        if attempts:
            latest = attempts[-1]
            warnings.extend(
                f"Run {number} of this work is marked not valid."
                for number in self._runs.invalid_numbers(latest.runs)
            )
            failed = [c.name for c in latest.checks if c.result is CheckResult.FAILED]
            if failed:
                warnings.append(f"Failed checks reported: {', '.join(failed)}.")
            elif not latest.checks and not latest.no_checks_reason:
                warnings.append("No checks were reported for the latest attempt.")
        return warnings

    def _apply_review_to_task(self, row: AgentTaskRow, decision: str, comment: str) -> str:
        if decision == "approve":
            self._records.attempts.close(row.id, AttemptStatus.APPROVED, self._now)
            self._records.attempts.set_latest_status(row.id, AttemptStatus.APPROVED)
            self._records.tasks.update(
                row.id,
                state=TaskState.APPROVED,
                last_word=comment[:300] or "Approved by person.",
            )
            return TaskState.APPROVED.value
        self._records.attempts.close(row.id, AttemptStatus.SENT_BACK, self._now)
        self._records.attempts.set_latest_status(row.id, AttemptStatus.SENT_BACK)
        self._records.tasks.update(
            row.id,
            **NOT_HELD,
            last_word=f"Sent back: {comment[:250]}",
        )
        return TaskState.QUEUED.value

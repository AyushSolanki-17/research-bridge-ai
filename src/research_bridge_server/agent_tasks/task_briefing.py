"""What an agent reads before it starts: the task, and nothing about other work."""

from collections.abc import Callable, Mapping

from sqlalchemy import Connection

from research_bridge_server.agent_tasks.access import TaskRecords
from research_bridge_server.agent_tasks.input_rules import branch_from_title
from research_bridge_server.agent_tasks.models import AgentAttempt, AgentQuestion, AgentTaskRow
from research_bridge_server.comments.models import TicketComment
from research_bridge_server.comments.service import CommentService
from research_bridge_server.tickets.service import TicketService

DecisionRecordReader = Callable[[Connection, str, str, str, set[str]], list[dict[str, object]]]
_decision_record_reader: DecisionRecordReader | None = None


def set_decision_record_reader(reader: DecisionRecordReader) -> None:
    """Register the function that reads accepted decision records for a ticket."""
    global _decision_record_reader
    _decision_record_reader = reader


class TaskBriefing:
    """Writes the briefing of a task. It never changes anything."""

    def __init__(
        self, records: TaskRecords, tickets: TicketService, comments: CommentService
    ) -> None:
        self._records = records
        self._tickets = tickets
        self._comments = comments

    def write(self, row: AgentTaskRow) -> dict[str, object]:
        """Return the goal, the checks and earlier reports, and name what was left out."""
        found = self._tickets.find(row.ticket_id)
        ticket = found.ticket
        comments = self._comments.list_for_ticket(ticket.id)
        history = self._tickets.history_of(ticket.id)
        attempts = self._records.attempts.list_for_tasks([row.id])
        left_out: list[str] = ["other tickets", "unrelated history", "other projects"]
        if history:
            left_out.append(f"{len(history)} history lines")
        branch = row.branch or branch_from_title(ticket.title, row.id)
        answered = [
            q for q in self._records.questions.list_for_tasks([row.id]) if q.answer is not None
        ]
        return {
            "task_id": row.id,
            "ticket_key": found.graph.key(ticket),
            "title": ticket.title,
            "goal": ticket.description,
            "checks": list(ticket.checks),
            "reason": ticket.reason,
            "repository": row.repository,
            "branch": branch,
            **_worktree_entries(branch),
            "file_warnings": list(row.file_warnings),
            "attachments": list(row.attachments),
            "limits": row.limits,
            "run_environment": {"RESEARCH_BRIDGE_TASK": row.id},
            "latest_comment": comments[0].text if comments else None,
            "comments": [_comment_entry(comment) for comment in comments[1:]],
            "reports": [_report_entry(attempt) for attempt in attempts if attempt.summary],
            "left_out": left_out,
            "answers": [answer_entry(q) for q in answered],
            "decision_records": _accepted_records(self._records, row),
        }


def answer_entry(question: AgentQuestion) -> Mapping[str, object]:
    """Return one answered question as an agent reads it."""
    answered_at = question.answered_at
    return {
        "question_id": question.id,
        "question": question.question,
        "answer": question.answer,
        "answered_at": answered_at.isoformat() if answered_at else None,
    }


def _worktree_entries(branch: str) -> dict[str, object]:
    return {
        "worktree_command": f"git worktree add .worktrees/{branch} -b {branch}",
        "worktree_note": (
            "Work in your own Git worktree on this branch. Run the command yourself; "
            "the app never creates folders or branches. If the branch exists already, run "
            f"git worktree add .worktrees/{branch} {branch}"
        ),
    }


def _comment_entry(comment: TicketComment) -> dict[str, object]:
    return {
        "id": comment.id,
        "text": comment.text,
        "kind": comment.kind,
        "created_at": comment.created_at.isoformat(),
    }


def _accepted_records(records: TaskRecords, row: AgentTaskRow) -> list[dict[str, object]]:
    if _decision_record_reader is None:
        return []
    return _decision_record_reader(
        records.tasks._conn,
        records.tasks._org,
        row.project_id,
        row.ticket_id,
        set(row.changed_files),
    )


def _report_entry(attempt: AgentAttempt) -> dict[str, object]:
    return {
        "attempt_id": attempt.id,
        "agent": attempt.agent_name,
        "model": attempt.agent_model,
        "status": attempt.status.value,
        "not_done": list(attempt.not_done),
        "summary": attempt.summary,
        "problems": attempt.problems,
    }

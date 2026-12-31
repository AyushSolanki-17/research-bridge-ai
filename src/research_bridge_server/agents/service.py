"""Rules and actions for the agent queue, shared by web routes and MCP tools."""

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from uuid import uuid4

from sqlalchemy import Connection

from research_bridge_server.accounts.passwords import hash_token, new_token
from research_bridge_server.accounts.person import Person
from research_bridge_server.agents.errors import (
    AgentConnectionNotFound,
    AgentForbidden,
    AgentQuestionNotFound,
    AgentTaskNotFound,
    AgentUnauthorized,
    TaskAlreadyTaken,
    TaskRefused,
)
from research_bridge_server.agents.models import (
    MAX_COMMITS,
    MAX_TEXT_LENGTH,
    AgentActivity,
    AgentAttempt,
    AgentCaller,
    AgentConnection,
    AgentQuestion,
    AgentTask,
    AgentTaskRow,
    AttemptStatus,
    CheckResult,
    OpenQuestionNotice,
    TaskState,
    TaskTicketSummary,
    WorkReport,
    effective_task_state,
)
from research_bridge_server.agents.store import AgentStore, find_connection_by_token_hash
from research_bridge_server.errors import InputInvalid
from research_bridge_server.projects.models import Project
from research_bridge_server.projects.service import ProjectService
from research_bridge_server.tickets.comments import CommentStore, TicketComment
from research_bridge_server.tickets.errors import MoveRefused
from research_bridge_server.tickets.models import Ticket, TicketState
from research_bridge_server.tickets.service import TicketFilter, TicketOnBoard, TicketService

_ACTIVE_STATES = frozenset({TaskState.TAKEN, TaskState.ASKING, TaskState.NO_NEWS})


@dataclass(frozen=True, slots=True)
class NewTaskOptions:
    """Options when queueing one or more tickets for agents."""

    repository: str = ""
    branch: str = ""
    for_agent: str | None = None
    attachments: tuple[str, ...] = ()
    limits: dict[str, object] | None = None


def authenticate_agent_token(connection: Connection, raw_token: str, now: datetime) -> AgentCaller:
    """Validate an agent bearer token and return the caller it represents."""
    if not raw_token:
        raise AgentUnauthorized("An agent token is required to call /mcp in server mode.")
    found = find_connection_by_token_hash(connection, hash_token(raw_token))
    if found is None:
        raise AgentUnauthorized("This agent token is not recognized.")
    if found.revoked_at is not None:
        raise AgentUnauthorized("This agent token was cancelled and can no longer be used.")
    if found.expires_at <= now:
        raise AgentUnauthorized("This agent token has expired. Create a new connection.")
    store = AgentStore(connection, found.organization_id)
    store.touch_connection(found.id, now)
    person = Person(
        id=f"agent-connection:{found.id}",
        organization_id=found.organization_id,
        name=found.name,
        role="member",
    )
    return AgentCaller(
        person=person,
        connection_id=found.id,
        allowed_project_ids=frozenset(found.project_ids),
    )


class AgentService:
    """Operations on agent connections, tasks, attempts, and questions."""

    def __init__(
        self,
        connection: Connection,
        person: Person,
        now: datetime,
        *,
        allowed_project_ids: frozenset[str] | None = None,
        connection_id: str | None = None,
    ) -> None:
        self._store = AgentStore(connection, person.organization_id)
        self._comments = CommentStore(connection, person.organization_id)
        self._projects = ProjectService(connection, person, now)
        self._tickets = TicketService(connection, person, now, self._projects)
        self._person = person
        self._now = now
        self._allowed_project_ids = allowed_project_ids
        self._connection_id = connection_id

    def create_connection(
        self, name: str, project_ids: Sequence[str], expires_at: datetime
    ) -> tuple[AgentConnection, str]:
        """Create a token-based agent connection scoped to the given projects."""
        cleaned_name = name.strip()
        if not cleaned_name:
            raise InputInvalid("Give the agent connection a name.")
        if expires_at.tzinfo is None or expires_at.utcoffset() is None:
            raise InputInvalid(
                "The connection end date must include a timezone offset (for example, ending in Z)."
            )
        if expires_at <= self._now:
            raise InputInvalid("The connection end date must be in the future.")
        unique_projects = tuple(dict.fromkeys(project_ids))
        if not unique_projects:
            raise InputInvalid("Choose at least one project for this agent connection.")
        for project_id in unique_projects:
            self._projects.find(project_id)
        token = new_token()
        item = AgentConnection(
            id=str(uuid4()),
            organization_id=self._person.organization_id,
            name=cleaned_name,
            project_ids=unique_projects,
            expires_at=expires_at,
            revoked_at=None,
            last_seen_at=None,
            created_by=self._person.id,
            created_at=self._now,
        )
        self._store.add_connection(item, hash_token(token))
        return item, token

    def test_connection(self, connection_id: str) -> dict[str, object]:
        """Report whether an agent using this connection has ever called the server."""
        found = self._store.find_connection(connection_id)
        if found is None:
            raise AgentConnectionNotFound(
                "There is no such agent connection. It may be in another organization."
            )
        if found.revoked_at is not None:
            message = "This connection was cancelled."
        elif found.expires_at <= self._now:
            message = "This connection has expired."
        elif found.last_seen_at is None:
            message = "This agent has never called the server yet."
        else:
            message = f"Last called at {found.last_seen_at.isoformat()}."
        return {
            "id": found.id,
            "name": found.name,
            "connected": found.last_seen_at is not None
            and found.revoked_at is None
            and found.expires_at > self._now,
            "last_seen_at": found.last_seen_at.isoformat() if found.last_seen_at else None,
            "message": message,
        }

    def list_connections(self) -> list[AgentConnection]:
        """List all agent connections in this organization."""
        return self._store.list_connections()

    def revoke_connection(self, connection_id: str) -> None:
        """Cancel an agent connection so its token stops working immediately."""
        if not self._store.revoke_connection(connection_id, self._now):
            existing = self._store.find_connection(connection_id)
            if existing is None:
                raise AgentConnectionNotFound(
                    "There is no such agent connection. It may be in another organization."
                )

    def create_tasks(
        self,
        project_id: str,
        *,
        ticket_id: str | None = None,
        sprint_id: str | None = None,
        options: NewTaskOptions | None = None,
    ) -> list[AgentTask]:
        """Queue one ticket or every open ticket in a sprint."""
        opts = options or NewTaskOptions()
        project = self._projects.find(project_id)
        if ticket_id is not None:
            on_board = self._tickets.find(ticket_id)
            if on_board.ticket.project_id != project.id:
                raise AgentTaskNotFound("That ticket does not belong to this project.")
            tickets = [on_board.ticket]
        elif sprint_id is not None:
            found = self._tickets.find_all(project.id, TicketFilter(sprint=sprint_id))
            tickets = [entry.ticket for entry in found if entry.ticket.state is TicketState.TODO]
        else:
            raise InputInvalid("Provide either ticket_id or sprint_id.")

        created: list[AgentTask] = []
        for ticket in tickets:
            if self._store.has_open_task_for_ticket(ticket.id):
                continue
            task_id = str(uuid4())
            branch = opts.branch.strip() or _branch_from_title(ticket.title, task_id)
            row = AgentTaskRow(
                id=task_id,
                organization_id=self._person.organization_id,
                project_id=project.id,
                ticket_id=ticket.id,
                state=TaskState.QUEUED,
                repository=opts.repository.strip(),
                branch=branch,
                for_agent=opts.for_agent.strip() if opts.for_agent else None,
                attachments=tuple(opts.attachments),
                limits=dict(opts.limits or {}),
                agent_name=None,
                agent_model=None,
                agent_computer=None,
                connection_id=None,
                last_word="",
                last_seen_at=None,
                version=1,
                created_by=self._person.id,
                created_at=self._now,
            )
            self._store.add_task(row)
            created.append(self._hydrate(row, project, ticket))
        return created

    def list_queue(
        self, *, project_id: str | None = None, state: TaskState | None = None
    ) -> list[AgentTask]:
        """List tasks visible to the caller."""
        allowed = self._visible_project_ids(project_id)
        if allowed is not None and not allowed:
            return []
        rows = self._store.list_tasks(project_ids=allowed)
        tasks = [self._hydrate(row) for row in rows]
        if state is not None:
            return [task for task in tasks if task.state is state]
        return tasks

    def get_task(self, task_id: str) -> AgentTask:
        """Return one task if it is in the caller's organization and allowed projects."""
        row = self._require_task(task_id)
        return self._hydrate(row)

    def take_task(
        self, task_id: str, *, agent: str, model: str, computer: str = ""
    ) -> dict[str, object]:
        """Atomically claim a queued task for an agent and exact model."""
        agent_name = agent.strip()
        model_name = model.strip()
        if not agent_name or not model_name:
            raise InputInvalid("take_task requires both the agent name and its exact model.")
        row = self._require_task(task_id, for_update=True)
        if row.state not in {TaskState.QUEUED, TaskState.SENT_BACK}:
            holder = row.agent_name or "another agent"
            raise TaskAlreadyTaken(
                f"This task cannot be taken because it is currently '{row.state.value}' "
                f"(held by {holder}). Pick a queued task instead."
            )
        on_board = self._tickets.find(row.ticket_id)
        if on_board.ticket.state is TicketState.TODO:
            try:
                self._tickets.move(
                    row.ticket_id,
                    {"to": TicketState.IN_PROGRESS, "version": on_board.ticket.version},
                )
            except MoveRefused as error:
                if not self._sprint_needs_in_review(on_board):
                    raise TaskRefused(str(error)) from error
        self._store.update_task(
            row.id,
            state=TaskState.TAKEN,
            agent_name=agent_name,
            agent_model=model_name,
            agent_computer=computer.strip(),
            connection_id=self._connection_id,
            last_seen_at=self._now,
            last_word=f"Taken by {agent_name} ({model_name}).",
        )
        attempt = AgentAttempt(
            id=str(uuid4()),
            task_id=row.id,
            project_id=row.project_id,
            connection_id=self._connection_id,
            agent_name=agent_name,
            agent_model=model_name,
            agent_computer=computer.strip(),
            branch=row.branch,
            started_at=self._now,
            ended_at=None,
            summary="",
            status=AttemptStatus.ACTIVE,
        )
        self._store.add_attempt(attempt)
        self._record_activity(row, attempt.id, "taken", f"Taken by {agent_name} ({model_name}).")
        answers = self._consume_answers(row.id)
        refreshed = self._hydrate(self._require_task(row.id))
        return {
            "task_id": refreshed.id,
            "ticket_key": refreshed.ticket.key,
            "title": refreshed.ticket.title,
            "state": refreshed.state.value,
            "attempt_id": attempt.id,
            "answers": answers,
        }

    def read_task(self, task_id: str) -> dict[str, object]:
        """Return only what the agent needs for this task, and name what was left out."""
        row = self._require_task(task_id)
        self._touch_if_holder(row)
        on_board = self._tickets.find(row.ticket_id)
        ticket = on_board.ticket
        comments = self._comments.list_for_ticket(ticket.id)
        history = self._tickets.history_of(ticket.id)
        attempts = self._store.list_attempts(row.id)
        latest_comment = comments[0].text if comments else (history[0].text if history else None)
        earlier_comments = [
            {"id": c.id, "text": c.text, "kind": c.kind, "created_at": c.created_at.isoformat()}
            for c in comments[1:]
        ]
        reports = [
            {
                "attempt_id": a.id,
                "agent": a.agent_name,
                "model": a.agent_model,
                "status": a.status.value,
                "summary": a.summary,
            }
            for a in attempts
            if a.summary
        ]
        left_out: list[str] = ["other tickets", "unrelated history", "other projects"]
        if len(history) > 1:
            left_out.append(f"{len(history) - 1} earlier history lines")
        answers = self._consume_answers(row.id)
        branch = row.branch or _branch_from_title(ticket.title, row.id)
        return {
            "task_id": row.id,
            "ticket_key": on_board.board.key(ticket),
            "title": ticket.title,
            "goal": ticket.description,
            "checks": list(ticket.checks),
            "reason": ticket.reason,
            "repository": row.repository,
            "branch": branch,
            "worktree_command": f"git worktree add .worktrees/{branch} -b {branch}",
            "worktree_note": (
                "Work in your own Git worktree on this branch. Run the command yourself; "
                "the app never creates folders or branches."
            ),
            "file_warnings": list(row.file_warnings),
            "attachments": list(row.attachments),
            "limits": row.limits,
            "latest_comment": latest_comment,
            "comments": earlier_comments,
            "reports": reports,
            "left_out": left_out,
            "answers": answers,
        }

    def list_comments(self, ticket_id: str) -> list[TicketComment]:
        """List comments on a ticket, newest first."""
        self._tickets.find(ticket_id)
        return self._comments.list_for_ticket(ticket_id)

    def add_comment(self, ticket_id: str, text: str, kind: str = "comment") -> TicketComment:
        """Add a person's comment to a ticket."""
        cleaned = _check_text(text, "Comment", required=True)
        on_board = self._tickets.find(ticket_id)
        return self._comments.add(
            project_id=on_board.ticket.project_id,
            ticket_id=ticket_id,
            author_id=self._person.id,
            text=cleaned,
            now=self._now,
            kind=kind,
        )

    def review_ticket(
        self, ticket_id: str, *, decision: str, version: int, comment: str = ""
    ) -> dict[str, object]:
        """Let a person approve (Done) or send back (requeue) a ticket in Review."""
        if decision not in {"approve", "send_back"}:
            raise InputInvalid("decision must be 'approve' or 'send_back'.")
        cleaned_comment = _check_text(comment, "Comment", required=(decision == "send_back"))
        on_board = self._tickets.find(ticket_id)
        target_state = TicketState.DONE if decision == "approve" else TicketState.IN_PROGRESS
        moved = self._tickets.move(ticket_id, {"to": target_state, "version": version})
        if cleaned_comment:
            self._comments.add(
                project_id=on_board.ticket.project_id,
                ticket_id=ticket_id,
                author_id=self._person.id,
                text=cleaned_comment,
                now=self._now,
                kind=decision,
            )
        task_row = self._store.find_latest_task_for_ticket(ticket_id)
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

    def _review_warnings(self, task_id: str) -> list[str]:
        warnings: list[str] = []
        questions = self._store.list_questions(task_id)
        open_count = sum(1 for q in questions if q.answered_at is None)
        if open_count:
            warnings.append(f"{open_count} open agent question(s) are unanswered.")
        attempts = self._store.list_attempts(task_id)
        if attempts:
            latest = attempts[-1]
            failed = [c.name for c in latest.checks if c.result is CheckResult.FAILED]
            if failed:
                warnings.append(f"Failed checks reported: {', '.join(failed)}.")
            elif not latest.checks and not latest.no_checks_reason:
                warnings.append("No checks were reported for the latest attempt.")
        return warnings

    def _apply_review_to_task(self, row: AgentTaskRow, decision: str, comment: str) -> str:
        if decision == "approve":
            self._store.close_active_attempt(row.id, AttemptStatus.APPROVED, self._now)
            self._store.update_latest_attempt_status(row.id, AttemptStatus.APPROVED)
            self._store.update_task(
                row.id,
                state=TaskState.APPROVED,
                last_word=comment[:300] or "Approved by person.",
            )
            return TaskState.APPROVED.value
        self._store.close_active_attempt(
            row.id, AttemptStatus.SENT_BACK, self._now, summary=comment
        )
        self._store.update_latest_attempt_status(row.id, AttemptStatus.SENT_BACK)
        self._store.update_task(
            row.id,
            state=TaskState.QUEUED,
            agent_name=None,
            agent_model=None,
            agent_computer=None,
            connection_id=None,
            last_word=f"Sent back: {comment[:250]}",
        )
        return TaskState.QUEUED.value

    def add_progress(
        self,
        task_id: str,
        note: str,
        *,
        runs: Sequence[str] = (),
        changed_files: Sequence[str] = (),
        commits: Sequence[str] = (),
    ) -> dict[str, object]:
        """Record a short progress update from the agent holding the task."""
        cleaned = _check_text(note, "Progress note", required=True)
        row = self._require_active_holder(task_id)
        if runs:
            self._store.append_runs_to_active_attempt(row.id, runs)
        if commits:
            self._store.append_commits_to_active_attempt(row.id, commits)
        warnings = self._merge_changed_files(row, changed_files)
        self._store.update_task(row.id, last_word=cleaned, last_seen_at=self._now)
        active = self._store.find_active_attempt(row.id)
        self._record_activity(row, active.id if active else None, "progress", cleaned)
        answers = self._consume_answers(row.id)
        return {
            "task_id": row.id,
            "state": row.state.value,
            "saved": True,
            "warnings": warnings,
            "answers": answers,
        }

    def ask_question(self, task_id: str, question: str) -> dict[str, object]:
        """Pause the task with a question that appears on the person's home page."""
        cleaned = question.strip()
        if not cleaned:
            raise InputInvalid("Question must not be empty.")
        row = self._require_active_holder(task_id)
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
        self._store.add_question(item)
        self._store.update_task(
            row.id,
            state=TaskState.ASKING,
            last_word=f"Question: {cleaned[:200]}",
            last_seen_at=self._now,
        )
        active = self._store.find_active_attempt(row.id)
        self._record_activity(row, active.id if active else None, "question", cleaned)
        answers = self._consume_answers(row.id)
        return {
            "task_id": row.id,
            "question_id": item.id,
            "state": TaskState.ASKING.value,
            "answers": answers,
        }

    def answer_question(self, question_id: str, answer: str) -> AgentTask:
        """Save a person's answer and let the agent resume on its next call."""
        cleaned = answer.strip()
        if not cleaned:
            raise InputInvalid("Answer must not be empty.")
        question = self._store.find_question(question_id)
        if question is None:
            raise AgentQuestionNotFound(
                "There is no such agent question. It may be in another organization."
            )
        self._store.answer_question(question.id, cleaned, self._person.id, self._now)
        row = self._require_task(question.task_id)
        if row.state is TaskState.ASKING:
            self._store.update_task(row.id, state=TaskState.TAKEN, last_word="Question answered.")
        return self._hydrate(self._require_task(row.id))

    def report_result(
        self, task_id: str, report: WorkReport, *, changed_files: Sequence[str] = ()
    ) -> dict[str, object]:
        """Finish the agent's attempt with a structured work report and move ticket to Review."""
        validated = _validate_report(report)
        row = self._require_active_holder(task_id)
        warnings = self._merge_changed_files(row, changed_files)
        on_board = self._tickets.find(row.ticket_id)
        if on_board.ticket.state is TicketState.IN_PROGRESS:
            try:
                self._tickets.move(
                    row.ticket_id, {"to": TicketState.REVIEW, "version": on_board.ticket.version}
                )
            except MoveRefused as error:
                raise TaskRefused(str(error)) from error
        closed = self._store.close_active_attempt_with_report(row.id, validated, self._now)
        self._store.update_task(
            row.id,
            state=TaskState.IN_REVIEW,
            last_word=validated.summary[:300],
            last_seen_at=self._now,
        )
        self._record_activity(row, closed.id if closed else None, "reported", validated.summary)
        answers = self._consume_answers(row.id)
        return {
            "task_id": row.id,
            "state": TaskState.IN_REVIEW.value,
            "ticket_state": TicketState.REVIEW.value,
            "warnings": warnings,
            "answers": answers,
        }

    def ticket_work(self, ticket_id: str) -> list[AgentAttempt]:
        """Return every recorded agent attempt for one ticket."""
        self._tickets.find(ticket_id)
        return self._store.list_attempts_for_ticket(ticket_id)

    def project_activity(
        self, project_id: str, after: datetime | None = None
    ) -> list[AgentActivity]:
        """Return agent activity events for one project."""
        self._projects.find(project_id)
        return self._store.list_activity(project_id, after=after)

    def give_back_task(self, task_id: str, reason: str = "") -> dict[str, object]:
        """Return a taken task to the queue so another agent can take it."""
        row = self._require_active_holder(task_id)
        note = reason.strip() or "Returned to queue by agent."
        self._store.close_active_attempt(row.id, AttemptStatus.GIVEN_BACK, self._now, summary=note)
        self._store.update_task(
            row.id,
            state=TaskState.QUEUED,
            agent_name=None,
            agent_model=None,
            agent_computer=None,
            connection_id=None,
            last_word=note[:300],
            last_seen_at=self._now,
        )
        answers = self._consume_answers(row.id)
        return {"task_id": row.id, "state": TaskState.QUEUED.value, "answers": answers}

    def take_back_task(self, task_id: str) -> AgentTask:
        """Let a person pull a task back into the queue."""
        row = self._require_task(task_id, for_update=True)
        if row.state not in _ACTIVE_STATES:
            raise TaskRefused(
                f"Only a taken, asking, or no_news task can be taken back. This one is "
                f"'{row.state.value}'."
            )
        self._store.close_active_attempt(
            row.id, AttemptStatus.TAKEN_BACK, self._now, summary="Taken back by person."
        )
        self._store.update_task(
            row.id,
            state=TaskState.QUEUED,
            agent_name=None,
            agent_model=None,
            agent_computer=None,
            connection_id=None,
            last_word="Taken back by person and returned to queue.",
        )
        return self._hydrate(self._require_task(row.id))

    def list_open_question_notices(self) -> list[OpenQuestionNotice]:
        """Return unanswered questions across all projects for the home page."""
        return self._store.list_open_question_notices()

    def _visible_project_ids(self, requested_project_id: str | None) -> list[str] | None:
        if requested_project_id is not None:
            if (
                self._allowed_project_ids is not None
                and requested_project_id not in self._allowed_project_ids
            ):
                raise AgentForbidden("Your agent token does not allow access to this project.")
            self._projects.find(requested_project_id)
            return [requested_project_id]
        if self._allowed_project_ids is not None:
            return sorted(self._allowed_project_ids)
        return None

    def _require_task(self, task_id: str, *, for_update: bool = False) -> AgentTaskRow:
        row = self._store.find_task(task_id, for_update=for_update)
        if row is None:
            raise AgentTaskNotFound("There is no such task. It may be in another organization.")
        if (
            self._allowed_project_ids is not None
            and row.project_id not in self._allowed_project_ids
        ):
            raise AgentTaskNotFound("There is no such task. It may be outside your token.")
        return row

    def _require_active_holder(self, task_id: str) -> AgentTaskRow:
        row = self._require_task(task_id, for_update=True)
        if row.state not in _ACTIVE_STATES:
            raise TaskRefused(
                f"This task is '{row.state.value}'. Take a queued task before updating it."
            )
        if self._connection_id is not None and row.connection_id != self._connection_id:
            raise AgentForbidden("Another agent holds this task.")
        return row

    def _merge_changed_files(self, row: AgentTaskRow, changed_files: Sequence[str]) -> list[str]:
        cleaned = [item.strip() for item in changed_files if item.strip()]
        if not cleaned:
            return list(row.file_warnings)
        merged = tuple(dict.fromkeys([*row.changed_files, *cleaned]))
        warnings = list(row.file_warnings)
        others = self._store.list_open_tasks_in_repository(row.repository, row.id)
        for other in others:
            overlap = sorted(set(merged) & set(other.changed_files))
            if not overlap:
                continue
            files_text = ", ".join(overlap)
            mine = f"File overlap with task {other.id} in {row.repository}: {files_text}."
            theirs = f"File overlap with task {row.id} in {row.repository}: {files_text}."
            if mine not in warnings:
                warnings.append(mine)
            other_warnings = list(other.file_warnings)
            if theirs not in other_warnings:
                other_warnings.append(theirs)
                self._store.update_task(other.id, file_warnings=other_warnings)
        self._store.update_task(row.id, changed_files=list(merged), file_warnings=warnings)
        return warnings

    def _sprint_needs_in_review(self, on_board: TicketOnBoard) -> bool:
        ticket = on_board.ticket
        if not ticket.sprint_id or ticket.block or not ticket.checks or not ticket.needs:
            return False
        by_id = {entry.id: entry for entry in on_board.board.shown}
        needed = [by_id.get(need_id) for need_id in ticket.needs]
        if any(item is None for item in needed):
            return False
        return all(
            item.state is TicketState.DONE
            or (item.sprint_id == ticket.sprint_id and item.state is TicketState.REVIEW)
            for item in needed
            if item is not None
        )

    def _record_activity(
        self, row: AgentTaskRow, attempt_id: str | None, kind: str, text: str
    ) -> None:
        self._store.add_activity(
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

    def _touch_if_holder(self, row: AgentTaskRow) -> None:
        if row.state in _ACTIVE_STATES and (
            self._connection_id is None or row.connection_id == self._connection_id
        ):
            self._store.update_task(row.id, last_seen_at=self._now)

    def _consume_answers(self, task_id: str) -> list[Mapping[str, object]]:
        unseen = self._store.mark_answers_seen(task_id, self._now)
        return [
            {
                "question_id": q.id,
                "question": q.question,
                "answer": q.answer,
                "answered_at": q.answered_at.isoformat() if q.answered_at else None,
            }
            for q in unseen
        ]

    def _hydrate(
        self,
        row: AgentTaskRow,
        project: Project | None = None,
        ticket: Ticket | None = None,
    ) -> AgentTask:
        proj = project or self._projects.find(row.project_id)
        tkt = ticket or self._tickets.find(row.ticket_id).ticket
        summary = TaskTicketSummary(
            id=tkt.id,
            project_id=proj.id,
            project_short_name=proj.short_name,
            project_name=proj.name,
            number=tkt.number,
            key=f"{proj.short_name}-{tkt.number}",
            title=tkt.title,
            state=tkt.state.value,
            priority=tkt.priority.value,
        )
        questions = tuple(self._store.list_questions(row.id))
        attempts = tuple(self._store.list_attempts(row.id))
        state = effective_task_state(row.state, row.last_seen_at, self._now)
        return AgentTask(
            id=row.id,
            ticket=summary,
            state=state,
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
            questions=questions,
            attempts=attempts,
            changed_files=row.changed_files,
            file_warnings=row.file_warnings,
        )


def _branch_from_title(title: str, task_id: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")
    base = slug[:48].rstrip("-") or "task"
    return f"{base}-{task_id[:6]}"


def _check_text(value: str, label: str, *, required: bool = False) -> str:
    cleaned = value.strip()
    if required and not cleaned:
        raise InputInvalid(f"{label} must not be empty.")
    if len(cleaned) > MAX_TEXT_LENGTH:
        raise InputInvalid(f"{label} must be at most {MAX_TEXT_LENGTH} characters.")
    return cleaned


def _validate_report(report: WorkReport) -> WorkReport:
    summary = _check_text(report.summary, "Summary", required=True)
    problems = _check_text(report.problems, "Problems")
    no_checks_reason = _check_text(report.no_checks_reason, "Reason for no checks")
    if not report.checks and not no_checks_reason:
        raise InputInvalid(
            "report_result requires at least one check, or a no_checks_reason explaining why."
        )
    if len(report.commits) > MAX_COMMITS:
        raise InputInvalid(f"At most {MAX_COMMITS} commits may be listed in one report.")
    for item in report.not_done:
        _check_text(item, "not_done item")
    for check in report.checks:
        _check_text(check.name, "Check name", required=True)
        _check_text(check.note, "Check note")
    return WorkReport(
        summary=summary,
        checks=report.checks,
        no_checks_reason=no_checks_reason,
        commits=tuple(c.strip() for c in report.commits if c.strip()),
        problems=problems,
        not_done=tuple(item.strip() for item in report.not_done if item.strip()),
        runs=tuple(r.strip() for r in report.runs if r.strip()),
        artifacts=tuple(a.strip() for a in report.artifacts if a.strip()),
        pull_requests=tuple(p.strip() for p in report.pull_requests if p.strip()),
    )

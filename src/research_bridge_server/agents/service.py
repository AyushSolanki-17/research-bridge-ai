"""Rules and actions for the agent queue, shared by web routes and MCP tools."""

import json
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
    MAX_ATTACHMENTS,
    MAX_COMMITS,
    MAX_ITEMS,
    MAX_NAME_LENGTH,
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
from research_bridge_server.projects.errors import PartTurnedOff, ProjectNotFound
from research_bridge_server.projects.models import Project, ProjectState
from research_bridge_server.projects.service import ProjectService
from research_bridge_server.runs.errors import RunNotFound
from research_bridge_server.runs.models import RunState
from research_bridge_server.runs.service import RunService
from research_bridge_server.tickets.comments import CommentStore, TicketComment
from research_bridge_server.tickets.errors import MoveRefused
from research_bridge_server.tickets.models import Ticket, TicketState
from research_bridge_server.tickets.service import TicketFilter, TicketService

_ACTIVE_STATES = frozenset({TaskState.TAKEN, TaskState.ASKING, TaskState.NO_NEWS})
_WORKABLE_STATES = frozenset({TicketState.TODO, TicketState.IN_PROGRESS})
_BRANCH_NAME = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9._-]|/(?![./]))*")
_TICKET_KEY = re.compile(r"\b[A-Za-z]{2,5}-[0-9]+\b")


@dataclass(frozen=True, slots=True)
class NewTaskOptions:
    """Options when queueing one or more tickets for agents."""

    repository: str = ""
    branch: str = ""
    for_agent: str | None = None
    attachments: tuple[str, ...] = ()
    limits: dict[str, object] | None = None


def revoke_connections_made_by(
    connection: Connection, organization_id: str, person_id: str, now: datetime
) -> None:
    """Cancel the agent tokens of a person who loses access to the organization."""
    AgentStore(connection, organization_id).revoke_connections_by(person_id, now)


def link_run_to_task(
    connection: Connection, organization_id: str, project_id: str, task_id: str, run_id: str
) -> None:
    """List a run that a script sent under the attempt that holds its task.

    A task that is unknown, in another project or not held is left alone: the run is still saved.
    """
    store = AgentStore(connection, organization_id)
    task = store.find_task(task_id, for_update=True)
    if task is not None and task.project_id == project_id:
        store.append_runs_to_active_attempt(task.id, [run_id])


def follow_board_move(
    connection: Connection, person: Person, now: datetime, ticket_id: str
) -> None:
    """Keep a ticket's task in step after a person moved the ticket on the board."""
    AgentService(connection, person, now).follow_ticket(ticket_id)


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
        self._runs = RunService(connection, person, now, self._projects)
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
        """Queue one ticket, or every To do ticket in a sprint. A queued ticket is left out.

        Raises TaskRefused for a ticket past In progress and for a branch that another task has.
        """
        opts = options or NewTaskOptions()
        _check_options(opts)
        project = self._projects.lock(project_id)
        if ticket_id is not None:
            ticket = self._queueable_ticket(project, ticket_id)
            tickets = [] if self._store.has_open_task_for_ticket(ticket.id) else [ticket]
        elif sprint_id is not None:
            tickets = self._queueable_in_sprint(project, sprint_id, opts)
        else:
            raise InputInvalid("Provide either ticket_id or sprint_id.")
        return [self._queue(project, ticket, opts) for ticket in tickets]

    def _queueable_ticket(self, project: Project, ticket_id: str) -> Ticket:
        ticket = self._tickets.find(ticket_id).ticket
        if ticket.project_id != project.id:
            raise AgentTaskNotFound("That ticket does not belong to this project.")
        if ticket.state not in _WORKABLE_STATES:
            raise TaskRefused(
                f"This ticket is in {ticket.state.label}. Move it back to In progress to queue it."
            )
        return ticket

    def _queueable_in_sprint(
        self, project: Project, sprint_id: str, opts: NewTaskOptions
    ) -> list[Ticket]:
        if not self._tickets.has_sprint(project.id, sprint_id):
            raise AgentTaskNotFound("There is no such sprint in this project.")
        if opts.branch.strip():
            raise InputInvalid("Leave branch empty for a sprint. Every task gets its own branch.")
        found = self._tickets.find_all(project.id, TicketFilter(sprint=sprint_id))
        return [
            entry.ticket
            for entry in found
            if entry.ticket.state is TicketState.TODO
            and not self._store.has_open_task_for_ticket(entry.ticket.id)
        ]

    def _queue(self, project: Project, ticket: Ticket, opts: NewTaskOptions) -> AgentTask:
        task_id = str(uuid4())
        repository = opts.repository.strip()
        branch = opts.branch.strip() or _branch_from_title(ticket.title, task_id)
        if self._store.is_branch_in_use(repository, branch):
            raise TaskRefused("Another task already has this branch. Choose another one.")
        row = AgentTaskRow(
            id=task_id,
            organization_id=self._person.organization_id,
            project_id=project.id,
            ticket_id=ticket.id,
            state=TaskState.QUEUED,
            repository=repository,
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
        return self._hydrate(row, project, ticket)

    def list_queue(
        self, *, project_id: str | None = None, state: TaskState | None = None
    ) -> list[AgentTask]:
        """List tasks visible to the caller."""
        allowed = self._visible_project_ids(project_id)
        if allowed is not None and not allowed:
            return []
        rows = self._store.list_tasks(project_ids=allowed)
        tasks = [self._hydrate(row) for row in rows if self._is_shown(row)]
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
        computer_name = computer.strip()
        if not agent_name or not model_name:
            raise InputInvalid("take_task requires both the agent name and its exact model.")
        if max(len(agent_name), len(model_name), len(computer_name)) > MAX_NAME_LENGTH:
            raise InputInvalid(f"Each name must be at most {MAX_NAME_LENGTH} characters.")
        row = self._lock_task(task_id)
        if row.state not in {TaskState.QUEUED, TaskState.SENT_BACK}:
            holder = row.agent_name or "another agent"
            raise TaskAlreadyTaken(
                f"This task cannot be taken because it is currently '{row.state.value}' "
                f"(held by {holder}). Pick a queued task instead."
            )
        self._require_meant_for(row, agent_name)
        self._start_ticket(row.ticket_id)
        self._store.update_task(
            row.id,
            state=TaskState.TAKEN,
            agent_name=agent_name,
            agent_model=model_name,
            agent_computer=computer_name,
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
            agent_computer=computer_name,
            branch=row.branch,
            started_at=self._now,
            ended_at=None,
            summary="",
            status=AttemptStatus.ACTIVE,
        )
        self._store.add_attempt(attempt)
        refreshed = self._require_task(row.id)
        self._record_activity(
            refreshed, attempt.id, "taken", f"Taken by {agent_name} ({model_name})."
        )
        task = self._hydrate(refreshed)
        return {
            "task_id": task.id,
            "ticket_key": task.ticket.key,
            "title": task.ticket.title,
            "state": task.state.value,
            "attempt_id": attempt.id,
            "answers": self._consume_answers(row.id),
        }

    def _require_meant_for(self, row: AgentTaskRow, agent_name: str) -> None:
        """Refuse a task that the person kept for another agent.

        With a token the connection's name counts, because an agent cannot choose it. Without
        one there is only the name that the agent gives.
        """
        if row.for_agent is None:
            return
        caller = agent_name
        if self._connection_id is not None:
            connection = self._store.find_connection(self._connection_id)
            caller = connection.name if connection else ""
        if caller.strip().casefold() != row.for_agent.strip().casefold():
            raise TaskRefused(f"This task is for {row.for_agent}. Take another task.")

    def change_for_agent(self, task_id: str, for_agent: str | None) -> AgentTask:
        """Keep a waiting task for one agent, or open it to any."""
        row = self._lock_task(task_id)
        if row.state not in {TaskState.QUEUED, TaskState.SENT_BACK}:
            raise TaskRefused(
                f"Only a waiting task can be given to another agent. This one is "
                f"'{row.state.value}'. Take it back first."
            )
        self._store.update_task(row.id, for_agent=(for_agent or "").strip() or None)
        return self._hydrate(self._require_task(row.id))

    def _start_ticket(self, ticket_id: str) -> None:
        ticket = self._tickets.find(ticket_id).ticket
        if ticket.block:
            raise TaskRefused("This ticket is blocked. Take another task.")
        if ticket.state is TicketState.TODO:
            try:
                self._tickets.start_in_sprint(ticket.id, ticket.version)
            except MoveRefused as error:
                raise TaskRefused(str(error)) from error
        elif ticket.state is not TicketState.IN_PROGRESS:
            raise TaskRefused(
                f"This ticket is in {ticket.state.label}, so there is nothing to do on it."
            )

    def read_task(self, task_id: str, attempt_id: str | None = None) -> dict[str, object]:
        """Return only what the agent needs for this task, and name what was left out."""
        row = self._require_task(task_id)
        active = self._store.find_active_attempt(row.id)
        is_token_holder = (
            self._connection_id is not None and row.connection_id == self._connection_id
        )
        is_holder = active is not None and (is_token_holder or attempt_id == active.id)
        if is_holder:
            self._store.update_task(row.id, last_seen_at=self._now)
        on_board = self._tickets.find(row.ticket_id)
        ticket = on_board.ticket
        comments = self._comments.list_for_ticket(ticket.id)
        history = self._tickets.history_of(ticket.id)
        attempts = self._store.list_attempts(row.id)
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
                "not_done": list(a.not_done),
                "summary": a.summary,
                "problems": a.problems,
            }
            for a in attempts
            if a.summary
        ]
        left_out: list[str] = ["other tickets", "unrelated history", "other projects"]
        if history:
            left_out.append(f"{len(history)} history lines")
        branch = row.branch or _branch_from_title(ticket.title, row.id)
        answered = [q for q in self._store.list_questions(row.id) if q.answer is not None]
        task: dict[str, object] = {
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
                "the app never creates folders or branches. If the branch exists already, run "
                f"git worktree add .worktrees/{branch} {branch}"
            ),
            "file_warnings": list(row.file_warnings),
            "attachments": list(row.attachments),
            "limits": row.limits,
            "run_environment": {"RESEARCH_BRIDGE_TASK": row.id},
            "latest_comment": comments[0].text if comments else None,
            "comments": earlier_comments,
            "reports": reports,
            "left_out": left_out,
            "answers": [_answer_entry(q) for q in answered],
        }
        if is_holder and active is not None:
            task["attempt_id"] = active.id
        return task

    def hold_task(self, task_id: str, attempt_id: str) -> AgentTaskRow:
        """Return the task, locked, if this attempt is the one that holds it now.

        Raises AgentTaskNotFound, TaskRefused or AgentForbidden.
        """
        row = self._lock_task(task_id)
        if row.state not in _ACTIVE_STATES:
            raise TaskRefused(
                f"This task is '{row.state.value}'. Take a queued task before updating it."
            )
        if self._connection_id is not None and row.connection_id != self._connection_id:
            raise AgentForbidden("Another agent holds this task.")
        active = self._store.find_active_attempt(row.id)
        if active is None or active.id != attempt_id:
            raise AgentForbidden(
                "This attempt_id no longer holds the task. It was taken back and given to "
                "another attempt. Stop work on it."
            )
        return row

    def visible_task(self, task_id: str) -> AgentTaskRow:
        """Return the task if the caller may see it. Raises AgentTaskNotFound."""
        return self._require_task(task_id)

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
        ticket = self._tickets.find(ticket_id).ticket
        ticket.require_version(version)
        if ticket.state is not TicketState.REVIEW:
            raise TaskRefused(
                f"Only a ticket in Review can be approved or sent back. This one is in "
                f"{ticket.state.label}."
            )
        target_state = TicketState.DONE if decision == "approve" else TicketState.IN_PROGRESS
        moved = self._tickets.move(ticket_id, {"to": target_state, "version": version})
        if cleaned_comment:
            self._comments.add(
                project_id=ticket.project_id,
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

    def follow_ticket(self, ticket_id: str) -> None:
        """Keep the ticket's task in step after a person moved the ticket on the board."""
        row = self._store.find_latest_task_for_ticket(ticket_id)
        if row is None or row.state is TaskState.APPROVED:
            return
        state = self._tickets.find(ticket_id).ticket.state
        if state is TicketState.DONE:
            self._apply_review_to_task(row, "approve", "")
        elif row.state is TaskState.IN_REVIEW and state in _WORKABLE_STATES:
            self._apply_review_to_task(row, "send_back", "Moved back on the board.")
        elif row.state in _ACTIVE_STATES and state is TicketState.TODO:
            self.take_back_task(row.id)

    def _review_warnings(self, task_id: str) -> list[str]:
        warnings: list[str] = []
        questions = self._store.list_questions(task_id)
        open_count = sum(1 for q in questions if q.answered_at is None)
        if open_count:
            warnings.append(f"{open_count} open agent question(s) are unanswered.")
        attempts = self._store.list_attempts(task_id)
        if attempts:
            latest = attempts[-1]
            warnings.extend(self._run_warnings(latest.runs))
            failed = [c.name for c in latest.checks if c.result is CheckResult.FAILED]
            if failed:
                warnings.append(f"Failed checks reported: {', '.join(failed)}.")
            elif not latest.checks and not latest.no_checks_reason:
                warnings.append("No checks were reported for the latest attempt.")
        return warnings

    def _run_warnings(self, run_ids: Sequence[str]) -> list[str]:
        warnings: list[str] = []
        for run_id in run_ids:
            try:
                run = self._runs.find(run_id)
            except RunNotFound:
                continue
            if run.state is RunState.NOT_VALID:
                warnings.append(f"Run {run.number} of this work is marked not valid.")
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
        self._store.close_active_attempt(row.id, AttemptStatus.SENT_BACK, self._now)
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
        attempt_id: str,
        note: str,
        *,
        runs: Sequence[str] = (),
        changed_files: Sequence[str] = (),
        commits: Sequence[str] = (),
    ) -> dict[str, object]:
        """Record a short progress update from the agent holding the task."""
        cleaned = _check_text(note, "Progress note", required=True)
        runs = _check_items(runs, "runs")
        commits = _check_items(commits, "commits")
        changed_files = _check_items(changed_files, "changed_files")
        row = self.hold_task(task_id, attempt_id)
        self._check_commit_total(row.id, commits)
        if runs:
            self._store.append_runs_to_active_attempt(row.id, runs)
        if commits:
            self._store.append_commits_to_active_attempt(row.id, commits)
        warnings = self._merge_changed_files(row, changed_files)
        self._store.update_task(row.id, last_word=cleaned, last_seen_at=self._now)
        self._record_activity(row, attempt_id, "progress", cleaned)
        return {
            "task_id": row.id,
            "state": row.state.value,
            "saved": True,
            "warnings": warnings,
            "answers": self._consume_answers(row.id),
        }

    def ask_question(self, task_id: str, attempt_id: str, question: str) -> dict[str, object]:
        """Pause the task with a question that appears on the person's home page."""
        cleaned = _check_text(question, "Question", required=True)
        row = self.hold_task(task_id, attempt_id)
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
        self._record_activity(row, attempt_id, "question", cleaned)
        return {
            "task_id": row.id,
            "question_id": item.id,
            "state": TaskState.ASKING.value,
            "answers": self._consume_answers(row.id),
        }

    def answer_question(self, question_id: str, answer: str) -> AgentTask:
        """Save a person's answer and let the agent resume on its next call."""
        cleaned = _check_text(answer, "Answer", required=True)
        question = self._store.find_question(question_id)
        if question is None:
            raise AgentQuestionNotFound(
                "There is no such agent question. It may be in another organization."
            )
        row = self._lock_task(question.task_id)
        if not self._store.answer_question(question.id, cleaned, self._person.id, self._now):
            raise TaskRefused("This question was answered already. Load the task again.")
        waiting = any(q.answered_at is None for q in self._store.list_questions(row.id))
        if row.state is TaskState.ASKING and not waiting:
            self._store.update_task(row.id, state=TaskState.TAKEN, last_word="Question answered.")
        return self._hydrate(self._require_task(row.id))

    def report_result(
        self,
        task_id: str,
        attempt_id: str,
        report: WorkReport,
        *,
        changed_files: Sequence[str] = (),
    ) -> dict[str, object]:
        """Finish the agent's attempt with a structured work report and move ticket to Review."""
        validated = _validate_report(report)
        changed_files = _check_items(changed_files, "changed_files")
        row = self.hold_task(task_id, attempt_id)
        self._check_commit_total(row.id, validated.commits)
        warnings = self._merge_changed_files(row, changed_files)
        ticket = self._tickets.find(row.ticket_id).ticket
        if ticket.state is TicketState.IN_PROGRESS:
            try:
                self._tickets.move(ticket.id, {"to": TicketState.REVIEW, "version": ticket.version})
            except MoveRefused as error:
                raise TaskRefused(str(error)) from error
        elif ticket.state is not TicketState.REVIEW:
            raise TaskRefused(
                f"The ticket is in {ticket.state.label}, so it cannot go to Review. Ask the person."
            )
        self._store.close_active_attempt_with_report(row.id, validated, self._now)
        self._store.update_task(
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

    def give_back_task(self, task_id: str, attempt_id: str, reason: str = "") -> dict[str, object]:
        """Return a taken task to the queue so another agent can take it."""
        note = _check_text(reason, "Reason") or "Returned to queue by agent."
        row = self.hold_task(task_id, attempt_id)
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
        return {
            "task_id": row.id,
            "state": TaskState.QUEUED.value,
            "answers": self._consume_answers(row.id),
        }

    def take_back_task(self, task_id: str) -> AgentTask:
        """Let a person pull a task back into the queue."""
        row = self._lock_task(task_id)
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
        notices = self._store.list_open_question_notices()
        return [n for n in notices if self._is_shown(self._require_task(n.task_id))]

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

    def _lock_task(self, task_id: str) -> AgentTaskRow:
        """Lock the project, then the task. This order keeps two changes from deadlocking."""
        self._projects.lock(self._require_task(task_id).project_id)
        return self._require_task(task_id, for_update=True)

    def _is_shown(self, row: AgentTaskRow) -> bool:
        """Whether the task's ticket can be seen: its part is on and its project exists."""
        try:
            project = self._projects.find(row.project_id)
            self._tickets.find(row.ticket_id)
        except (PartTurnedOff, ProjectNotFound):
            return False
        return project.state is not ProjectState.DELETED

    def _check_commit_total(self, task_id: str, new_commits: Sequence[str]) -> None:
        active = self._store.find_active_attempt(task_id)
        known = active.commits if active else ()
        if len(dict.fromkeys([*known, *new_commits])) > MAX_COMMITS:
            raise InputInvalid(f"At most {MAX_COMMITS} commits may be listed for one attempt.")

    def _merge_changed_files(self, row: AgentTaskRow, changed_files: Sequence[str]) -> list[str]:
        cleaned = [item.strip().removeprefix("./") for item in changed_files if item.strip()]
        if not cleaned:
            return list(row.file_warnings)
        merged = tuple(dict.fromkeys([*row.changed_files, *cleaned]))
        warnings = list(row.file_warnings)
        place = row.repository or "this project"
        for other in self._store.list_open_tasks_in_repository(row):
            overlap = sorted(set(merged) & set(other.changed_files))
            if not overlap:
                continue
            files_text = ", ".join(overlap)
            mine = f"File overlap with task {other.id} in {place}: {files_text}."
            theirs = f"File overlap with task {row.id} in {place}: {files_text}."
            if mine not in warnings:
                warnings.append(mine)
            if theirs not in other.file_warnings:
                self._store.update_task(other.id, file_warnings=[*other.file_warnings, theirs])
        self._store.update_task(row.id, changed_files=list(merged), file_warnings=warnings)
        return warnings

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

    def _consume_answers(self, task_id: str) -> list[Mapping[str, object]]:
        return [_answer_entry(q) for q in self._store.mark_answers_seen(task_id, self._now)]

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


def _answer_entry(question: AgentQuestion) -> Mapping[str, object]:
    answered_at = question.answered_at
    return {
        "question_id": question.id,
        "question": question.question,
        "answer": question.answer,
        "answered_at": answered_at.isoformat() if answered_at else None,
    }


def _branch_from_title(title: str, task_id: str) -> str:
    without_keys = _TICKET_KEY.sub(" ", title)
    slug = re.sub(r"[^a-z0-9]+", "-", without_keys.lower()).strip("-")
    base = slug[:48].rstrip("-") or "task"
    return f"{base}-{task_id[:6]}"


def _check_options(opts: NewTaskOptions) -> None:
    """Refuse a branch that is not a plain Git name, because agents run it in a command."""
    branch = opts.branch.strip()
    if branch and not _is_branch_name(branch):
        raise InputInvalid(
            "The branch may hold letters, digits, dots, hyphens, underscores and single slashes."
        )
    if len(opts.attachments) > MAX_ATTACHMENTS:
        raise InputInvalid(f"At most {MAX_ATTACHMENTS} attachments may be chosen.")
    if any(len(item) > MAX_NAME_LENGTH * 10 for item in opts.attachments):
        raise InputInvalid("Each attachment must be at most 2,000 characters.")
    try:
        limits = json.dumps(opts.limits or {}, allow_nan=False)
    except ValueError as error:
        raise InputInvalid("limits must hold only ordinary numbers and text.") from error
    if len(limits) > MAX_TEXT_LENGTH:
        raise InputInvalid(f"limits must be at most {MAX_TEXT_LENGTH} characters.")


def _is_branch_name(branch: str) -> bool:
    if not _BRANCH_NAME.fullmatch(branch) or ".." in branch:
        return False
    return not branch.endswith(("/", ".", ".lock"))


def _check_items(values: Sequence[str], label: str) -> tuple[str, ...]:
    if len(values) > MAX_ITEMS:
        raise InputInvalid(f"{label} may hold at most {MAX_ITEMS} entries.")
    return tuple(_check_text(value, f"Each entry of {label}") for value in values if value.strip())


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
    if len(report.checks) > MAX_ITEMS:
        raise InputInvalid(f"checks may hold at most {MAX_ITEMS} entries.")
    for check in report.checks:
        _check_text(check.name, "Check name", required=True)
        _check_text(check.note, "Check note")
    return WorkReport(
        summary=summary,
        checks=report.checks,
        no_checks_reason=no_checks_reason,
        commits=_check_items(report.commits, "commits"),
        problems=problems,
        not_done=_check_items(report.not_done, "not_done"),
        runs=_check_items(report.runs, "runs"),
        artifacts=_check_items(report.artifacts, "artifacts"),
        pull_requests=_check_items(report.pull_requests, "pull_requests"),
    )

"""What a person can do with the queue of agent tasks."""

from datetime import datetime
from uuid import uuid4

from research_bridge_server.agent_connections.models import AgentCaller
from research_bridge_server.agent_tasks.access import TaskAccess, TaskRecords
from research_bridge_server.agent_tasks.exceptions import (
    AgentQuestionNotFound,
    AgentTaskNotFound,
    TaskRefused,
)
from research_bridge_server.agent_tasks.input_rules import (
    NewTaskOptions,
    branch_from_title,
    check_options,
    check_text,
)
from research_bridge_server.agent_tasks.models import (
    ACTIVE_STATES,
    NOT_HELD,
    WAITING_STATES,
    WORKABLE_STATES,
    AgentActivity,
    AgentAttempt,
    AgentTask,
    AgentTaskRow,
    AttemptStatus,
    OpenQuestionNotice,
    TaskState,
)
from research_bridge_server.agent_tasks.task_details import TaskDetails
from research_bridge_server.core.exceptions import InvalidInputError
from research_bridge_server.projects.models import Project
from research_bridge_server.projects.service import ProjectService
from research_bridge_server.tickets.models import Ticket, TicketState
from research_bridge_server.tickets.service import TicketFilter, TicketService


class TaskQueueService:
    """The queue of the caller's organization, inside one transaction."""

    def __init__(
        self,
        records: TaskRecords,
        projects: ProjectService,
        tickets: TicketService,
        caller: AgentCaller,
        now: datetime,
    ) -> None:
        self._records = records
        self._projects = projects
        self._tickets = tickets
        self._access = TaskAccess(records, projects, caller)
        self._details = TaskDetails(records, projects, tickets, now)
        self._person = caller.person
        self._now = now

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
        check_options(opts)
        project = self._projects.lock(project_id)
        if ticket_id is not None:
            wanted = [self._queueable_ticket(project, ticket_id)]
        elif sprint_id is not None:
            wanted = self._todo_in_sprint(project, sprint_id, opts)
        else:
            raise InvalidInputError("Provide either ticket_id or sprint_id.")
        queued = self._records.tasks.tickets_with_open_task([ticket.id for ticket in wanted])
        tickets = [ticket for ticket in wanted if ticket.id not in queued]
        rows = [self._new_task(project, ticket, opts) for ticket in tickets]
        if self._records.tasks.branches_in_use(opts.repository.strip(), [r.branch for r in rows]):
            raise TaskRefused("Another task already has this branch. Choose another one.")
        self._records.tasks.add_all(rows)
        return self._details.of_new(project, tickets, rows)

    def _queueable_ticket(self, project: Project, ticket_id: str) -> Ticket:
        ticket = self._tickets.find(ticket_id).ticket
        if ticket.project_id != project.id:
            raise AgentTaskNotFound("That ticket does not belong to this project.")
        if ticket.state not in WORKABLE_STATES:
            raise TaskRefused(
                f"This ticket is in {ticket.state.label}. Move it back to In progress to queue it."
            )
        return ticket

    def _todo_in_sprint(
        self, project: Project, sprint_id: str, opts: NewTaskOptions
    ) -> list[Ticket]:
        if not self._tickets.has_sprint(project.id, sprint_id):
            raise AgentTaskNotFound("There is no such sprint in this project.")
        if opts.branch.strip():
            raise InvalidInputError(
                "Leave branch empty for a sprint. Every task gets its own branch."
            )
        wanted = TicketFilter(sprint=sprint_id, state=TicketState.TODO)
        return [entry.ticket for entry in self._tickets.find_all(project.id, wanted)]

    def _new_task(self, project: Project, ticket: Ticket, opts: NewTaskOptions) -> AgentTaskRow:
        task_id = str(uuid4())
        return AgentTaskRow(
            id=task_id,
            organization_id=self._person.organization_id,
            project_id=project.id,
            ticket_id=ticket.id,
            state=TaskState.QUEUED,
            repository=opts.repository.strip(),
            branch=opts.branch.strip() or branch_from_title(ticket.title, task_id),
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

    def list_queue(
        self, *, project_id: str | None = None, state: TaskState | None = None
    ) -> list[AgentTask]:
        """List tasks that the caller may see and whose tickets are shown."""
        rows = self._records.tasks.list_all(
            project_ids=self._access.visible_project_ids(project_id)
        )
        tasks = self._details.of_shown(rows)
        # The shown state depends on the time, so the database cannot filter by it.
        return [task for task in tasks if state is None or task.state is state]

    def get_task(self, task_id: str) -> AgentTask:
        """Return one task. Raises AgentTaskNotFound."""
        return self._details.of(self._access.require(task_id))

    def change_for_agent(self, task_id: str, for_agent: str | None) -> AgentTask:
        """Keep a waiting task for one agent, or open it to any."""
        row = self._access.lock(task_id)
        if row.state not in WAITING_STATES:
            raise TaskRefused(
                f"Only a waiting task can be given to another agent. This one is "
                f"'{row.state.value}'. Take it back first."
            )
        self._records.tasks.update(row.id, for_agent=(for_agent or "").strip() or None)
        return self._details.of(self._access.require(row.id))

    def take_back(self, task_id: str) -> AgentTask:
        """Let a person pull a task back into the queue."""
        row = self._access.lock(task_id)
        if row.state not in ACTIVE_STATES:
            raise TaskRefused(
                f"Only a taken, asking, or no_news task can be taken back. This one is "
                f"'{row.state.value}'."
            )
        self._records.attempts.close(
            row.id, AttemptStatus.TAKEN_BACK, self._now, summary="Taken back by person."
        )
        self._records.tasks.update(
            row.id,
            **NOT_HELD,
            last_word="Taken back by person and returned to queue.",
        )
        return self._details.of(self._access.require(row.id))

    def answer_question(self, question_id: str, answer: str) -> AgentTask:
        """Save a person's answer and let the agent resume on its next call."""
        cleaned = check_text(answer, "Answer", required=True)
        question = self._records.questions.find(question_id)
        if question is None:
            raise AgentQuestionNotFound(
                "There is no such agent question. It may be in another organization."
            )
        row = self._access.lock(question.task_id)
        if not self._records.questions.answer(question.id, cleaned, self._person.id, self._now):
            raise TaskRefused("This question was answered already. Load the task again.")
        waiting = any(
            q.answered_at is None for q in self._records.questions.list_for_tasks([row.id])
        )
        if row.state is TaskState.ASKING and not waiting:
            self._records.tasks.update(
                row.id, state=TaskState.TAKEN, last_word="Question answered."
            )
        return self._details.of(self._access.require(row.id))

    def ticket_work(self, ticket_id: str) -> list[AgentAttempt]:
        """Return every recorded agent attempt for one ticket."""
        self._tickets.find(ticket_id)
        return self._records.attempts.list_for_ticket(ticket_id)

    def project_activity(
        self, project_id: str, after: datetime | None = None
    ) -> list[AgentActivity]:
        """Return agent activity events for one project."""
        self._projects.find(project_id)
        return self._records.activity.list_for_project(project_id, after=after)

    def list_open_questions(self) -> list[OpenQuestionNotice]:
        """Return the questions that wait for an answer, where their tickets are shown."""
        notices = self._records.questions.list_open()
        shown = self._details.shown_tickets({notice.project_id for notice in notices})
        return [notice for notice in notices if notice.ticket_id in shown]

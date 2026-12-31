"""Request and response schemas for the agent queue API."""

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, model_validator

from research_bridge_server.agents.models import (
    AgentActivity,
    AgentAttempt,
    AgentConnection,
    AgentQuestion,
    AgentTask,
    AttemptStatus,
    CheckResult,
    ReportedCheck,
    TaskState,
    TaskTicketSummary,
)
from research_bridge_server.tickets.comments import TicketComment


class CreateConnectionBody(BaseModel):
    """Input to create a new agent connection token."""

    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=200)
    project_ids: list[str] = Field(min_length=1)
    expires_at: datetime


class ConnectionAnswer(BaseModel):
    """An agent connection without its secret token."""

    id: str
    name: str
    project_ids: list[str]
    expires_at: datetime
    revoked_at: datetime | None
    last_seen_at: datetime | None
    created_at: datetime

    @classmethod
    def from_model(cls, item: AgentConnection) -> "ConnectionAnswer":
        """Build from a domain model."""
        return cls(
            id=item.id,
            name=item.name,
            project_ids=list(item.project_ids),
            expires_at=item.expires_at,
            revoked_at=item.revoked_at,
            last_seen_at=item.last_seen_at,
            created_at=item.created_at,
        )


class CreatedConnectionAnswer(ConnectionAnswer):
    """Returned once when a connection is created; includes the bearer token."""

    token: str


class CreateTasksBody(BaseModel):
    """Input to queue one ticket or every todo ticket in a sprint."""

    model_config = ConfigDict(extra="forbid")

    ticket_id: str | None = None
    sprint_id: str | None = None
    repository: str = Field(default="", max_length=500)
    branch: str = Field(default="", max_length=200)
    for_agent: str | None = Field(default=None, max_length=200)
    attachments: list[str] = Field(default_factory=list)
    limits: dict[str, object] = Field(default_factory=dict)

    @model_validator(mode="after")
    def require_ticket_or_sprint(self) -> "CreateTasksBody":
        """Require exactly one of ticket_id or sprint_id."""
        if bool(self.ticket_id) == bool(self.sprint_id):
            raise ValueError("Provide either ticket_id or sprint_id, not both.")
        return self


class ChangeTaskBody(BaseModel):
    """Which agent a waiting task is for. null opens it to any agent."""

    for_agent: str | None = Field(max_length=200)


class ReviewTicketBody(BaseModel):
    """Person decision on a ticket in Review."""

    model_config = ConfigDict(extra="forbid")

    decision: str
    comment: str = Field(default="", max_length=10_000)
    version: int


class AddCommentBody(BaseModel):
    """Input to add a comment to a ticket."""

    model_config = ConfigDict(extra="forbid")

    text: str = Field(min_length=1, max_length=10_000)


class CommentAnswer(BaseModel):
    """One comment on a ticket."""

    id: str
    ticket_id: str
    author_id: str
    text: str
    kind: str
    created_at: datetime

    @classmethod
    def from_model(cls, item: TicketComment) -> "CommentAnswer":
        """Build from a domain model."""
        return cls(
            id=item.id,
            ticket_id=item.ticket_id,
            author_id=item.author_id,
            text=item.text,
            kind=item.kind,
            created_at=item.created_at,
        )


class AnswerQuestionBody(BaseModel):
    """Input to answer an agent's question."""

    model_config = ConfigDict(extra="forbid")

    answer: str = Field(min_length=1, max_length=10_000)


class TaskTicketAnswer(BaseModel):
    """Ticket summary inside a task response."""

    id: str
    project_id: str
    project_short_name: str
    project_name: str
    number: int
    key: str
    title: str
    state: str
    priority: str

    @classmethod
    def from_model(cls, item: TaskTicketSummary) -> "TaskTicketAnswer":
        """Build from a domain model."""
        return cls(
            id=item.id,
            project_id=item.project_id,
            project_short_name=item.project_short_name,
            project_name=item.project_name,
            number=item.number,
            key=item.key,
            title=item.title,
            state=item.state,
            priority=item.priority,
        )


class QuestionAnswer(BaseModel):
    """One question on a task."""

    id: str
    question: str
    answer: str | None
    answered_by: str | None
    answered_at: datetime | None
    created_at: datetime

    @classmethod
    def from_model(cls, item: AgentQuestion) -> "QuestionAnswer":
        """Build from a domain model."""
        return cls(
            id=item.id,
            question=item.question,
            answer=item.answer,
            answered_by=item.answered_by,
            answered_at=item.answered_at,
            created_at=item.created_at,
        )


class ReportedCheckAnswer(BaseModel):
    """One check reported by an agent."""

    name: str
    result: CheckResult
    note: str = ""

    @classmethod
    def from_model(cls, item: ReportedCheck) -> "ReportedCheckAnswer":
        """Build from a domain model."""
        return cls(name=item.name, result=item.result, note=item.note)


class AttemptAnswer(BaseModel):
    """One attempt on a task."""

    id: str
    agent: str
    model: str
    computer: str
    branch: str
    started_at: datetime
    ended_at: datetime | None
    commits: list[str]
    checks: list[ReportedCheckAnswer]
    no_checks_reason: str
    summary: str
    problems: str
    not_done: list[str]
    runs: list[str]
    artifacts: list[str]
    pull_requests: list[str]
    source: str
    status: AttemptStatus

    @classmethod
    def from_model(cls, item: AgentAttempt) -> "AttemptAnswer":
        """Build from a domain model."""
        return cls(
            id=item.id,
            agent=item.agent_name,
            model=item.agent_model,
            computer=item.agent_computer,
            branch=item.branch,
            started_at=item.started_at,
            ended_at=item.ended_at,
            commits=list(item.commits),
            checks=[ReportedCheckAnswer.from_model(c) for c in item.checks],
            no_checks_reason=item.no_checks_reason,
            summary=item.summary,
            problems=item.problems,
            not_done=list(item.not_done),
            runs=list(item.runs),
            artifacts=list(item.artifacts),
            pull_requests=list(item.pull_requests),
            source=item.source,
            status=item.status,
        )


class TicketWorkAnswer(BaseModel):
    """Every attempt recorded for a ticket."""

    attempts: list[AttemptAnswer]


class AgentActivityAnswer(BaseModel):
    """One event in a project's agent activity feed."""

    id: str
    project_id: str
    task_id: str
    attempt_id: str | None
    kind: str
    agent: str
    model: str
    text: str
    at: datetime

    @classmethod
    def from_model(cls, item: AgentActivity) -> "AgentActivityAnswer":
        """Build from a domain model."""
        return cls(
            id=item.id,
            project_id=item.project_id,
            task_id=item.task_id,
            attempt_id=item.attempt_id,
            kind=item.kind,
            agent=item.agent_name,
            model=item.agent_model,
            text=item.text,
            at=item.at,
        )


class TaskAnswer(BaseModel):
    """Public shape of a task in the queue."""

    id: str
    ticket: TaskTicketAnswer
    state: TaskState
    repository: str
    branch: str
    for_agent: str | None
    attachments: list[str]
    limits: dict[str, object]
    agent: str | None
    model: str | None
    computer: str | None
    last_word: str
    last_seen_at: datetime | None
    questions: list[QuestionAnswer]
    attempts: list[AttemptAnswer]
    changed_files: list[str]
    file_warnings: list[str]

    @classmethod
    def from_model(cls, task: AgentTask) -> "TaskAnswer":
        """Build from a domain model."""
        return cls(
            id=task.id,
            ticket=TaskTicketAnswer.from_model(task.ticket),
            state=task.state,
            repository=task.repository,
            branch=task.branch,
            for_agent=task.for_agent,
            attachments=list(task.attachments),
            limits=task.limits,
            agent=task.agent,
            model=task.model,
            computer=task.computer,
            last_word=task.last_word,
            last_seen_at=task.last_seen_at,
            questions=[QuestionAnswer.from_model(q) for q in task.questions],
            attempts=[AttemptAnswer.from_model(a) for a in task.attempts],
            changed_files=list(task.changed_files),
            file_warnings=list(task.file_warnings),
        )

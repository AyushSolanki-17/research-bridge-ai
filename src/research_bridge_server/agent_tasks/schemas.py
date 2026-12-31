"""Requests and responses of agent tasks."""

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, model_validator

from research_bridge_server.agent_tasks.models import (
    AgentActivity,
    AgentAttempt,
    AgentQuestion,
    AgentTask,
    AttemptStatus,
    CheckResult,
    ReportedCheck,
    TaskState,
    TaskTicketSummary,
)


class CreateTasksRequest(BaseModel):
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
    def require_ticket_or_sprint(self) -> "CreateTasksRequest":
        """Require exactly one of ticket_id or sprint_id."""
        if bool(self.ticket_id) == bool(self.sprint_id):
            raise ValueError("Provide either ticket_id or sprint_id, not both.")
        return self


class ChangeTaskRequest(BaseModel):
    """Which agent a waiting task is for. null opens it to any agent."""

    for_agent: str | None = Field(max_length=200)


class ReviewTicketRequest(BaseModel):
    """Person decision on a ticket in Review."""

    model_config = ConfigDict(extra="forbid")

    decision: str
    comment: str = Field(default="", max_length=10_000)
    version: int


class AnswerQuestionRequest(BaseModel):
    """Input to answer an agent's question."""

    model_config = ConfigDict(extra="forbid")

    answer: str = Field(min_length=1, max_length=10_000)


class TaskTicketResponse(BaseModel):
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
    def from_model(cls, item: TaskTicketSummary) -> "TaskTicketResponse":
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


class AgentQuestionResponse(BaseModel):
    """One question on a task."""

    id: str
    question: str
    answer: str | None
    answered_by: str | None
    answered_at: datetime | None
    created_at: datetime

    @classmethod
    def from_model(cls, item: AgentQuestion) -> "AgentQuestionResponse":
        """Build from a domain model."""
        return cls(
            id=item.id,
            question=item.question,
            answer=item.answer,
            answered_by=item.answered_by,
            answered_at=item.answered_at,
            created_at=item.created_at,
        )


class ReportedCheckResponse(BaseModel):
    """One check reported by an agent."""

    name: str
    result: CheckResult
    note: str = ""

    @classmethod
    def from_model(cls, item: ReportedCheck) -> "ReportedCheckResponse":
        """Build from a domain model."""
        return cls(name=item.name, result=item.result, note=item.note)


class AttemptResponse(BaseModel):
    """One attempt on a task."""

    id: str
    agent: str
    model: str
    computer: str
    branch: str
    started_at: datetime
    ended_at: datetime | None
    commits: list[str]
    checks: list[ReportedCheckResponse]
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
    def from_model(cls, item: AgentAttempt) -> "AttemptResponse":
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
            checks=[ReportedCheckResponse.from_model(c) for c in item.checks],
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


class TicketWorkResponse(BaseModel):
    """Every attempt recorded for a ticket."""

    attempts: list[AttemptResponse]


class AgentActivityResponse(BaseModel):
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
    def from_model(cls, item: AgentActivity) -> "AgentActivityResponse":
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


class TaskResponse(BaseModel):
    """Public shape of a task in the queue."""

    id: str
    ticket: TaskTicketResponse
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
    questions: list[AgentQuestionResponse]
    attempts: list[AttemptResponse]
    changed_files: list[str]
    file_warnings: list[str]

    @classmethod
    def from_model(cls, task: AgentTask) -> "TaskResponse":
        """Build from a domain model."""
        return cls(
            id=task.id,
            ticket=TaskTicketResponse.from_model(task.ticket),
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
            questions=[AgentQuestionResponse.from_model(q) for q in task.questions],
            attempts=[AttemptResponse.from_model(a) for a in task.attempts],
            changed_files=list(task.changed_files),
            file_warnings=list(task.file_warnings),
        )

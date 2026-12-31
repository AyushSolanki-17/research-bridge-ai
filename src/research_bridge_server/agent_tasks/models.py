"""Tasks in the agent queue, their attempts and their questions."""

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import StrEnum
from types import MappingProxyType

from research_bridge_server.tickets.models import TicketState

NO_NEWS_AFTER = timedelta(hours=2)
MAX_TEXT_LENGTH = 10_000
MAX_COMMITS = 200
MAX_NAME_LENGTH = 200
MAX_ITEMS = 1000
MAX_ATTACHMENTS = 100
ATTEMPT_SOURCE = "reported by the agent"


class TaskState(StrEnum):
    """The state of a task in the agent queue."""

    QUEUED = "queued"
    TAKEN = "taken"
    ASKING = "asking"
    IN_REVIEW = "in_review"
    APPROVED = "approved"
    SENT_BACK = "sent_back"
    NO_NEWS = "no_news"


ACTIVE_STATES = frozenset({TaskState.TAKEN, TaskState.ASKING, TaskState.NO_NEWS})
WAITING_STATES = frozenset({TaskState.QUEUED, TaskState.SENT_BACK})
WORKABLE_STATES = frozenset({TicketState.TODO, TicketState.IN_PROGRESS})
# A task that goes back to the queue forgets who held it.
NOT_HELD: Mapping[str, object] = MappingProxyType(
    {
        "state": TaskState.QUEUED,
        "agent_name": None,
        "agent_model": None,
        "agent_computer": None,
        "connection_id": None,
    }
)


class AttemptStatus(StrEnum):
    """How an attempt ended, or that it is still active."""

    ACTIVE = "active"
    REPORTED = "reported"
    GIVEN_BACK = "given_back"
    TAKEN_BACK = "taken_back"
    APPROVED = "approved"
    SENT_BACK = "sent_back"


@dataclass(frozen=True, slots=True)
class AgentQuestion:
    """A question asked by an agent that waits for a person's answer."""

    id: str
    task_id: str
    project_id: str
    question: str
    answer: str | None
    answered_by: str | None
    answered_at: datetime | None
    seen_by_agent_at: datetime | None
    created_at: datetime


class CheckResult(StrEnum):
    """Outcome of one check reported by an agent."""

    PASSED = "passed"
    FAILED = "failed"
    NOT_RUN = "not_run"


@dataclass(frozen=True, slots=True)
class ReportedCheck:
    """One check reported by an agent."""

    name: str
    result: CheckResult
    note: str = ""


@dataclass(frozen=True, slots=True)
class AgentActivity:
    """One recorded event on an agent task in a project."""

    id: str
    project_id: str
    task_id: str
    attempt_id: str | None
    kind: str
    agent_name: str
    agent_model: str
    text: str
    at: datetime


@dataclass(frozen=True, slots=True)
class WorkReport:
    """Structured result submitted by an agent when finishing an attempt."""

    summary: str
    checks: tuple[ReportedCheck, ...] = ()
    no_checks_reason: str = ""
    commits: tuple[str, ...] = ()
    problems: str = ""
    not_done: tuple[str, ...] = ()
    runs: tuple[str, ...] = ()
    artifacts: tuple[str, ...] = ()
    pull_requests: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class AgentAttempt:
    """One run by an agent on a task."""

    id: str
    task_id: str
    project_id: str
    connection_id: str | None
    agent_name: str
    agent_model: str
    agent_computer: str
    branch: str
    started_at: datetime
    ended_at: datetime | None
    summary: str
    status: AttemptStatus
    commits: tuple[str, ...] = ()
    checks: tuple[ReportedCheck, ...] = ()
    no_checks_reason: str = ""
    problems: str = ""
    not_done: tuple[str, ...] = ()
    runs: tuple[str, ...] = ()
    artifacts: tuple[str, ...] = ()
    pull_requests: tuple[str, ...] = ()
    source: str = ATTEMPT_SOURCE


@dataclass(frozen=True, slots=True)
class AgentTaskRow:
    """The stored row of a task in the agent queue."""

    id: str
    organization_id: str
    project_id: str
    ticket_id: str
    state: TaskState
    repository: str
    branch: str
    for_agent: str | None
    attachments: tuple[str, ...]
    limits: dict[str, object]
    agent_name: str | None
    agent_model: str | None
    agent_computer: str | None
    connection_id: str | None
    last_word: str
    last_seen_at: datetime | None
    version: int
    created_by: str
    created_at: datetime
    changed_files: tuple[str, ...] = ()
    file_warnings: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class TaskTicketSummary:
    """The ticket facts shown inside a task answer."""

    id: str
    project_id: str
    project_short_name: str
    project_name: str
    number: int
    key: str
    title: str
    state: str
    priority: str


@dataclass(frozen=True, slots=True)
class AgentTask:
    """A task with its ticket, questions, and attempts."""

    id: str
    ticket: TaskTicketSummary
    state: TaskState
    repository: str
    branch: str
    for_agent: str | None
    attachments: tuple[str, ...]
    limits: dict[str, object]
    agent: str | None
    model: str | None
    computer: str | None
    last_word: str
    last_seen_at: datetime | None
    questions: tuple[AgentQuestion, ...]
    attempts: tuple[AgentAttempt, ...]
    changed_files: tuple[str, ...] = ()
    file_warnings: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class OpenQuestionNotice:
    """An unanswered agent question that waits for a person."""

    id: str
    task_id: str
    project_id: str
    ticket_id: str
    ticket_number: int
    ticket_title: str
    question: str
    asked_at: datetime


def effective_task_state(
    state: TaskState, last_seen_at: datetime | None, now: datetime
) -> TaskState:
    """Return `no_news` when a taken task has not heard from its agent for 2 hours."""
    if (
        state is TaskState.TAKEN
        and last_seen_at is not None
        and now - last_seen_at >= NO_NEWS_AFTER
    ):
        return TaskState.NO_NEWS
    return state

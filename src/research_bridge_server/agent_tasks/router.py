"""The web addresses of agent tasks, their questions and their review."""

from datetime import datetime

from fastapi import APIRouter, status

from research_bridge_server.agent_tasks.dependencies import TaskQueue, TicketReview
from research_bridge_server.agent_tasks.input_rules import NewTaskOptions
from research_bridge_server.agent_tasks.models import TaskState
from research_bridge_server.agent_tasks.schemas import (
    AgentActivityResponse,
    AnswerQuestionRequest,
    AttemptResponse,
    ChangeTaskRequest,
    CreateTasksRequest,
    ReviewTicketRequest,
    TaskResponse,
    TicketWorkResponse,
)

router = APIRouter(prefix="/api", tags=["agents"])


@router.get("/agents/queue")
def list_queue(
    queue: TaskQueue, project_id: str | None = None, state: TaskState | None = None
) -> list[TaskResponse]:
    """List queued, active, and finished agent tasks."""
    return [
        TaskResponse.from_model(t) for t in queue.list_queue(project_id=project_id, state=state)
    ]


@router.post("/projects/{project_id}/tasks", status_code=status.HTTP_201_CREATED)
def create_tasks(project_id: str, body: CreateTasksRequest, queue: TaskQueue) -> list[TaskResponse]:
    """Queue one ticket or every todo ticket in a sprint for queue."""
    opts = NewTaskOptions(
        repository=body.repository,
        branch=body.branch,
        for_agent=body.for_agent,
        attachments=tuple(body.attachments),
        limits=body.limits,
    )
    created = queue.create_tasks(
        project_id, ticket_id=body.ticket_id, sprint_id=body.sprint_id, options=opts
    )
    return [TaskResponse.from_model(task) for task in created]


@router.post("/tickets/{ticket_id}/review")
def review_ticket(
    ticket_id: str, body: ReviewTicketRequest, review: TicketReview
) -> dict[str, object]:
    """Approve a ticket (moves to Done) or send it back to the queue with a comment."""
    return review.review_ticket(
        ticket_id, decision=body.decision, version=body.version, comment=body.comment
    )


@router.get("/tickets/{ticket_id}/work")
def get_ticket_work(ticket_id: str, queue: TaskQueue) -> TicketWorkResponse:
    """Return every recorded agent attempt for a ticket."""
    attempts = queue.ticket_work(ticket_id)
    return TicketWorkResponse(attempts=[AttemptResponse.from_model(item) for item in attempts])


@router.get("/projects/{project_id}/agent-activity")
def get_project_agent_activity(
    project_id: str, queue: TaskQueue, after: datetime | None = None
) -> list[AgentActivityResponse]:
    """Return agent activity for a project, optionally after a timestamp."""
    items = queue.project_activity(project_id, after=after)
    return [AgentActivityResponse.from_model(item) for item in items]


@router.get("/tasks/{task_id}")
def get_task(task_id: str, queue: TaskQueue) -> TaskResponse:
    """Return one task with its ticket, questions, and attempts."""
    return TaskResponse.from_model(queue.get_task(task_id))


@router.patch("/tasks/{task_id}")
def change_task(task_id: str, body: ChangeTaskRequest, queue: TaskQueue) -> TaskResponse:
    """Change which agent a waiting task is for."""
    return TaskResponse.from_model(queue.change_for_agent(task_id, body.for_agent))


@router.post("/tasks/{task_id}/take-back")
def take_back_task(task_id: str, queue: TaskQueue) -> TaskResponse:
    """Return an active task to the queue."""
    return TaskResponse.from_model(queue.take_back(task_id))


@router.post("/agent-questions/{question_id}/answer")
def answer_question(
    question_id: str, body: AnswerQuestionRequest, queue: TaskQueue
) -> TaskResponse:
    """Answer an agent's question so it can continue."""
    return TaskResponse.from_model(queue.answer_question(question_id, body.answer))

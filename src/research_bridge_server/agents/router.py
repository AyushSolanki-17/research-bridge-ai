"""Web routes for managing the agent queue, connections, and questions."""

from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response, status

from research_bridge_server.agents.models import TaskState
from research_bridge_server.agents.schemas import (
    AddCommentBody,
    AgentActivityAnswer,
    AnswerQuestionBody,
    AttemptAnswer,
    ChangeTaskBody,
    CommentAnswer,
    ConnectionAnswer,
    CreateConnectionBody,
    CreatedConnectionAnswer,
    CreateTasksBody,
    ReviewTicketBody,
    TaskAnswer,
    TicketWorkAnswer,
)
from research_bridge_server.agents.service import AgentService, NewTaskOptions
from research_bridge_server.agents.setup_text import SetupAgent, build_setup
from research_bridge_server.core.dependencies import CurrentPerson, CurrentTime, RequestTransaction

router = APIRouter(prefix="/api", tags=["agents"])


def _agents(
    connection: RequestTransaction,
    person: CurrentPerson,
    now: CurrentTime,
) -> AgentService:
    return AgentService(connection, person, now)


Agents = Annotated[AgentService, Depends(_agents)]


@router.get("/agents/queue")
def list_queue(
    agents: Agents, project_id: str | None = None, state: TaskState | None = None
) -> list[TaskAnswer]:
    """List queued, active, and finished agent tasks."""
    return [TaskAnswer.from_model(t) for t in agents.list_queue(project_id=project_id, state=state)]


@router.post("/projects/{project_id}/tasks", status_code=status.HTTP_201_CREATED)
def create_tasks(project_id: str, body: CreateTasksBody, agents: Agents) -> list[TaskAnswer]:
    """Queue one ticket or every todo ticket in a sprint for agents."""
    opts = NewTaskOptions(
        repository=body.repository,
        branch=body.branch,
        for_agent=body.for_agent,
        attachments=tuple(body.attachments),
        limits=body.limits,
    )
    created = agents.create_tasks(
        project_id, ticket_id=body.ticket_id, sprint_id=body.sprint_id, options=opts
    )
    return [TaskAnswer.from_model(task) for task in created]


@router.post("/tickets/{ticket_id}/review")
def review_ticket(ticket_id: str, body: ReviewTicketBody, agents: Agents) -> dict[str, object]:
    """Approve a ticket (moves to Done) or send it back to the queue with a comment."""
    return agents.review_ticket(
        ticket_id, decision=body.decision, version=body.version, comment=body.comment
    )


@router.get("/tickets/{ticket_id}/comments")
def list_ticket_comments(ticket_id: str, agents: Agents) -> list[CommentAnswer]:
    """List comments on a ticket, newest first."""
    return [CommentAnswer.from_model(item) for item in agents.list_comments(ticket_id)]


@router.post("/tickets/{ticket_id}/comments", status_code=status.HTTP_201_CREATED)
def add_ticket_comment(ticket_id: str, body: AddCommentBody, agents: Agents) -> CommentAnswer:
    """Add a person's comment to a ticket."""
    return CommentAnswer.from_model(agents.add_comment(ticket_id, body.text))


@router.get("/tickets/{ticket_id}/work")
def get_ticket_work(ticket_id: str, agents: Agents) -> TicketWorkAnswer:
    """Return every recorded agent attempt for a ticket."""
    attempts = agents.ticket_work(ticket_id)
    return TicketWorkAnswer(attempts=[AttemptAnswer.from_model(item) for item in attempts])


@router.get("/projects/{project_id}/agent-activity")
def get_project_agent_activity(
    project_id: str, agents: Agents, after: datetime | None = None
) -> list[AgentActivityAnswer]:
    """Return agent activity for a project, optionally after a timestamp."""
    items = agents.project_activity(project_id, after=after)
    return [AgentActivityAnswer.from_model(item) for item in items]


@router.get("/tasks/{task_id}")
def get_task(task_id: str, agents: Agents) -> TaskAnswer:
    """Return one task with its ticket, questions, and attempts."""
    return TaskAnswer.from_model(agents.get_task(task_id))


@router.patch("/tasks/{task_id}")
def change_task(task_id: str, body: ChangeTaskBody, agents: Agents) -> TaskAnswer:
    """Change which agent a waiting task is for."""
    return TaskAnswer.from_model(agents.change_for_agent(task_id, body.for_agent))


@router.post("/tasks/{task_id}/take-back")
def take_back_task(task_id: str, agents: Agents) -> TaskAnswer:
    """Return an active task to the queue."""
    return TaskAnswer.from_model(agents.take_back_task(task_id))


@router.post("/agent-questions/{question_id}/answer")
def answer_question(question_id: str, body: AnswerQuestionBody, agents: Agents) -> TaskAnswer:
    """Answer an agent's question so it can continue."""
    return TaskAnswer.from_model(agents.answer_question(question_id, body.answer))


@router.get("/agents/setup")
def get_setup(agent: SetupAgent, request: Request) -> dict[str, str]:
    """Return copy-ready MCP setup command and config snippet for an agent."""
    public = getattr(request.app.state, "public_address", None)
    base_url = str(public.url) if public is not None else str(request.base_url).rstrip("/")
    info = build_setup(agent, f"{base_url}/mcp")
    return {
        "command": info.command,
        "file": info.file,
        "text": info.text,
        "checked_on": info.checked_on,
    }


@router.get("/agents/connections/{connection_id}/test")
def test_connection(connection_id: str, agents: Agents) -> dict[str, object]:
    """Report when the agent using this connection last called, or that it never did."""
    return agents.test_connection(connection_id)


@router.get("/agents/connections")
def list_connections(agents: Agents) -> list[ConnectionAnswer]:
    """List all agent connections for this organization."""
    return [ConnectionAnswer.from_model(item) for item in agents.list_connections()]


@router.post("/agents/connections", status_code=status.HTTP_201_CREATED)
def create_connection(body: CreateConnectionBody, agents: Agents) -> CreatedConnectionAnswer:
    """Create a new agent connection token. The token is returned only once."""
    item, token = agents.create_connection(body.name, body.project_ids, body.expires_at)
    base = ConnectionAnswer.from_model(item)
    return CreatedConnectionAnswer(**base.model_dump(), token=token)


@router.delete("/agents/connections/{connection_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_connection(connection_id: str, agents: Agents) -> Response:
    """Revoke an agent connection token."""
    agents.revoke_connection(connection_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)

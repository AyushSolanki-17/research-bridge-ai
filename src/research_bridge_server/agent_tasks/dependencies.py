"""Builds the agent task services, for a request, an MCP call or another area."""

from dataclasses import dataclass
from datetime import datetime
from typing import Annotated

from fastapi import Depends
from sqlalchemy import Connection

from research_bridge_server.agent_connections.models import AgentCaller
from research_bridge_server.agent_tasks.access import TaskAccess, TaskRecords
from research_bridge_server.agent_tasks.queue_service import TaskQueueService
from research_bridge_server.agent_tasks.review_service import ReviewService
from research_bridge_server.agent_tasks.work_service import AgentWorkService
from research_bridge_server.comments.service import CommentService
from research_bridge_server.core.dependencies import CurrentPerson, CurrentTime, RequestTransaction
from research_bridge_server.projects.service import ProjectService
from research_bridge_server.runs.service import RunService
from research_bridge_server.tickets.dependencies import build_ticket_services


@dataclass(frozen=True, slots=True)
class AgentTaskServices:
    """The services of agent tasks, working in one transaction."""

    access: TaskAccess
    queue: TaskQueueService
    work: AgentWorkService
    review: ReviewService


def build_agent_task_services(
    connection: Connection, caller: AgentCaller, now: datetime
) -> AgentTaskServices:
    """Factory: connect the services with their repositories."""
    person = caller.person
    records = TaskRecords.of(connection, person.organization_id)
    projects = ProjectService(connection, person, now)
    tickets = build_ticket_services(connection, person, now, projects)
    comments = CommentService(connection, person, now)
    runs = RunService(connection, person, now, projects)
    access = TaskAccess(records, projects, caller)
    queue = TaskQueueService(records, projects, tickets.tickets, caller, now)
    return AgentTaskServices(
        access=access,
        queue=queue,
        work=AgentWorkService(records, access, tickets, comments, caller, now),
        review=ReviewService(records, queue, tickets, comments, runs, now),
    )


def agent_task_services(
    transaction: RequestTransaction, person: CurrentPerson, now: CurrentTime
) -> AgentTaskServices:
    """Give a route the services for this request. A person sees every project."""
    return build_agent_task_services(transaction, AgentCaller(person), now)


type _Services = Annotated[AgentTaskServices, Depends(agent_task_services)]


def task_queue(services: _Services) -> TaskQueueService:
    """Give a route the queue."""
    return services.queue


def ticket_review(services: _Services) -> ReviewService:
    """Give a route the review of finished work."""
    return services.review


type TaskQueue = Annotated[TaskQueueService, Depends(task_queue)]
type TicketReview = Annotated[ReviewService, Depends(ticket_review)]

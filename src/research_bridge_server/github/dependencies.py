"""Builds the GitHub service for a request."""

import os
from datetime import datetime
from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy import Connection

from research_bridge_server.core.dependencies import CurrentPerson, CurrentTime, RequestTransaction
from research_bridge_server.core.identity import Person
from research_bridge_server.github.contents_client import HttpContentsClient
from research_bridge_server.github.github_client import GitHubClient, HttpGitHubClient
from research_bridge_server.github.service import GitHubOptions, GitHubService
from research_bridge_server.projects.dependencies import Projects
from research_bridge_server.projects.service import ProjectService
from research_bridge_server.tickets.dependencies import Tickets, build_ticket_services


def github_options(request: Request) -> GitHubOptions:
    """Build client, secret key and run lookup from app state or defaults."""
    client: GitHubClient | None = getattr(request.app.state, "github_client", None)
    secrets_key: str = getattr(request.app.state, "secrets_key", None) or os.environ.get(
        "SECRETS_KEY", ""
    )
    runs_by_commit = getattr(request.app.state, "runs_by_commit", None)
    return GitHubOptions(
        client=client if client is not None else HttpGitHubClient(),
        secrets_key=secrets_key,
        runs_by_commit=runs_by_commit,
        contents=getattr(request.app.state, "contents_client", None) or HttpContentsClient(),
    )


def build_github_service(connection: Connection, person: Person, now: datetime) -> GitHubService:
    """Build the service for an MCP tool, which has no web request."""
    projects = ProjectService(connection, person, now)
    options = GitHubOptions(
        client=HttpGitHubClient(),
        secrets_key=os.environ.get("SECRETS_KEY", ""),
        contents=HttpContentsClient(),
    )
    tickets = build_ticket_services(connection, person, now, projects).tickets
    return GitHubService(connection, person, now, projects, tickets, options)


def github_service(
    transaction: RequestTransaction,
    person: CurrentPerson,
    now: CurrentTime,
    projects: Projects,
    tickets: Tickets,
    options: Annotated[GitHubOptions, Depends(github_options)],
) -> GitHubService:
    """Give a route the GitHub service for this request."""
    return GitHubService(transaction, person, now, projects, tickets, options)


type GitHub = Annotated[GitHubService, Depends(github_service)]

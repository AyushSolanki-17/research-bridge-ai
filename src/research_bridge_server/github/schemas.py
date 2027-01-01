"""Requests and responses for GitHub repositories and pull requests."""

from datetime import datetime
from typing import NotRequired, TypedDict

from pydantic import BaseModel, with_config

from research_bridge_server.core.schemas import STRICT
from research_bridge_server.github.models import (
    ChecksState,
    CommitLookup,
    PullRequest,
    PullRequestState,
    RepoAccess,
    Repository,
)


@with_config(STRICT)
class CreateRepositoryRequest(TypedDict):
    """Connect a GitHub repository to a project."""

    address: str
    access: NotRequired[RepoAccess]
    token: NotRequired[str | None]


@with_config(STRICT)
class LinkPullRequestRequest(TypedDict):
    """Link a GitHub pull request to a ticket."""

    url: str
    replace: NotRequired[bool]
    part_number: NotRequired[int | None]


class RepositoryResponse(BaseModel):
    """A connected repository. The token is never returned."""

    id: str
    project_id: str
    address: str
    owner: str
    name: str
    access: RepoAccess
    has_token: bool
    required_permissions: list[str]
    created_at: datetime

    @classmethod
    def of(cls, repo: Repository) -> "RepositoryResponse":
        """Build the answer without exposing secrets."""
        return cls(
            id=repo.id,
            project_id=repo.project_id,
            address=repo.address,
            owner=repo.owner,
            name=repo.name,
            access=repo.access,
            has_token=repo.encrypted_token is not None,
            required_permissions=list(repo.required_permissions),
            created_at=repo.created_at,
        )


class CheckItemResponse(BaseModel):
    """One check run on a pull request."""

    name: str
    state: ChecksState


class PullRequestResponse(BaseModel):
    """A linked pull request with its latest known GitHub state."""

    id: str
    repository_id: str
    ticket_id: str
    sprint_id: str | None
    part_number: int | None
    number: int
    url: str
    title: str
    branch: str
    state: PullRequestState
    checks_state: ChecksState
    checks_detail: list[CheckItemResponse]
    head_sha: str | None
    commits: list[str]
    last_error: str | None
    checked_at: datetime | None
    age_seconds: float | None

    @classmethod
    def of(cls, pr: PullRequest, now: datetime) -> "PullRequestResponse":
        """Build the answer including the age of the last GitHub sync."""
        return cls(
            id=pr.id,
            repository_id=pr.repository_id,
            ticket_id=pr.ticket_id,
            sprint_id=pr.sprint_id,
            part_number=pr.part_number,
            number=pr.number,
            url=pr.url,
            title=pr.title,
            branch=pr.branch,
            state=pr.state,
            checks_state=pr.checks_state,
            checks_detail=[
                CheckItemResponse(name=item.name, state=item.state) for item in pr.checks_detail
            ],
            head_sha=pr.head_sha,
            commits=list(pr.commits),
            last_error=pr.last_error,
            checked_at=pr.checked_at,
            age_seconds=pr.age_seconds(now),
        )


class CommitRunResponse(BaseModel):
    """A run recorded against a commit."""

    id: str
    number: int
    state: str
    ticket_id: str | None


class CommitLookupResponse(BaseModel):
    """Ticket, pull request and runs linked to a commit SHA."""

    repository_id: str
    sha: str
    ticket_id: str | None
    pull_request_id: str | None
    runs: list[CommitRunResponse]

    @classmethod
    def of(cls, lookup: CommitLookup) -> "CommitLookupResponse":
        """Build the answer."""
        return cls(
            repository_id=lookup.repository_id,
            sha=lookup.sha,
            ticket_id=lookup.ticket_id,
            pull_request_id=lookup.pull_request_id,
            runs=[
                CommitRunResponse(
                    id=run.id, number=run.number, state=run.state, ticket_id=run.ticket_id
                )
                for run in lookup.runs
            ],
        )

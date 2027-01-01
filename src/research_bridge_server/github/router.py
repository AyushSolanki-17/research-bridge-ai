"""Web routes for GitHub repositories, pull requests and commits."""

from fastapi import APIRouter, Response, status

from research_bridge_server.core.dependencies import CurrentTime
from research_bridge_server.github.dependencies import GitHub
from research_bridge_server.github.schemas import (
    CommitLookupResponse,
    CreateRepositoryRequest,
    LinkPullRequestRequest,
    PullRequestResponse,
    RepositoryResponse,
)

router = APIRouter(prefix="/api", tags=["github"])


@router.get("/projects/{project_id}/repositories")
def list_repositories(project_id: str, github: GitHub) -> list[RepositoryResponse]:
    """List repositories linked to a project."""
    return [RepositoryResponse.of(repo) for repo in github.list_repositories(project_id)]


@router.post("/projects/{project_id}/repositories", status_code=status.HTTP_201_CREATED)
def add_repository(
    project_id: str, new: CreateRepositoryRequest, github: GitHub
) -> RepositoryResponse:
    """Connect a GitHub repository to a project."""
    return RepositoryResponse.of(github.add_repository(project_id, new))


@router.delete("/repositories/{repository_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_repository(repository_id: str, github: GitHub) -> Response:
    """Disconnect a repository and delete its linked pull requests."""
    github.delete_repository(repository_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/tickets/{ticket_id}/pull-requests")
def list_pull_requests(
    ticket_id: str, github: GitHub, now: CurrentTime
) -> list[PullRequestResponse]:
    """Return pull requests linked to a ticket, refreshing stale entries."""
    return [PullRequestResponse.of(pr, now) for pr in github.list_ticket_pull_requests(ticket_id)]


@router.post("/tickets/{ticket_id}/pull-requests", status_code=status.HTTP_201_CREATED)
def link_pull_request(
    ticket_id: str, request: LinkPullRequestRequest, github: GitHub, now: CurrentTime
) -> PullRequestResponse:
    """Link a GitHub pull request to a ticket."""
    return PullRequestResponse.of(github.link_pull_request(ticket_id, request), now)


@router.post("/pull-requests/{pull_request_id}/refresh")
def refresh_pull_request(
    pull_request_id: str, github: GitHub, now: CurrentTime
) -> PullRequestResponse:
    """Refresh a pull request's state and checks from GitHub."""
    return PullRequestResponse.of(github.refresh_pull_request(pull_request_id), now)


@router.get("/commits/{repository_id}/{sha}")
def lookup_commit(repository_id: str, sha: str, github: GitHub) -> CommitLookupResponse:
    """Return the ticket, pull request and runs linked to a commit SHA."""
    return CommitLookupResponse.of(github.lookup_commit(repository_id, sha))

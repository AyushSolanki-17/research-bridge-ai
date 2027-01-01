"""Business rules for repositories, pull requests and commit lookups."""

import logging
from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from datetime import datetime
from uuid import uuid4

from sqlalchemy import Connection

from research_bridge_server.core.identity import Person
from research_bridge_server.github.builders import apply_snapshot, derive_part_number, new_pr
from research_bridge_server.github.contents_client import ContentsReader
from research_bridge_server.github.exceptions import (
    GitHubError,
    PullRequestAlreadyLinked,
    PullRequestNotFound,
    RepositoryAlreadyAdded,
    RepositoryNotFound,
)
from research_bridge_server.github.github_client import GitHubClient
from research_bridge_server.github.models import (
    CommitLookup,
    CommitRun,
    GitHubIssue,
    PullRequest,
    RepoAccess,
    Repository,
    parse_pr_url,
    parse_repo_address,
    permissions_for,
)
from research_bridge_server.github.repository import GitHubRepository
from research_bridge_server.github.schemas import (
    CreateRepositoryRequest,
    LinkPullRequestRequest,
)
from research_bridge_server.github.secrets import decrypt_token, encrypt_token
from research_bridge_server.projects.service import ProjectService
from research_bridge_server.tickets.service import TicketService

logger = logging.getLogger(__name__)

RunsByCommit = Callable[[Connection, str, str, str], Sequence[CommitRun]]


@dataclass(frozen=True, slots=True)
class GitHubOptions:
    """Client, encryption key and optional commit-run lookup."""

    client: GitHubClient
    secrets_key: str
    runs_by_commit: RunsByCommit | None = None
    contents: ContentsReader | None = None


class GitHubService:
    """Manages connected GitHub repositories and synced pull requests."""

    def __init__(
        self,
        connection: Connection,
        person: Person,
        now: datetime,
        projects: ProjectService,
        tickets: TicketService,
        options: GitHubOptions,
    ) -> None:
        self._conn = connection
        self._org = person.organization_id
        self._person = person
        self._now = now
        self._projects = projects
        self._tickets = tickets
        self._repo = GitHubRepository(connection, person.organization_id)
        self._client = options.client
        self._secrets_key = options.secrets_key
        self._runs_by_commit = options.runs_by_commit
        self._contents = options.contents

    def read_repository_file(self, project_id: str, path: str) -> str | None:
        """Return a file from the first connected repository that has it, or None."""
        if self._contents is None:
            return None
        for repo in self.list_repositories(project_id):
            try:
                token = decrypt_token(repo.encrypted_token, self._secrets_key)
                return self._contents.read_file(repo.owner, repo.name, path, token=token).content
            except GitHubError:
                continue
        return None

    def list_repositories(self, project_id: str) -> Sequence[Repository]:
        """Return repositories linked to a project."""
        self._projects.find(project_id)
        return self._repo.list_repositories(project_id)

    def add_repository(self, project_id: str, new: CreateRepositoryRequest) -> Repository:
        """Connect a GitHub repository to a project. Token is encrypted and never returned."""
        self._projects.lock(project_id)
        owner, name = parse_repo_address(new["address"])
        access = new.get("access", RepoAccess.READ)
        raw_token = (new.get("token") or "").strip()
        encrypted = encrypt_token(raw_token, self._secrets_key) if raw_token else None
        repo = Repository(
            id=str(uuid4()),
            project_id=project_id,
            address=f"https://github.com/{owner}/{name}",
            owner=owner,
            name=name,
            access=access,
            encrypted_token=encrypted,
            required_permissions=permissions_for(access),
            created_at=self._now,
        )
        if not self._repo.add_repository(repo, created_by=self._person.id):
            raise RepositoryAlreadyAdded(f"{owner}/{name} is already connected to this project.")
        logger.info("repository added", extra={"repository_id": repo.id, "project_id": project_id})
        return repo

    def get_repository(self, project_id: str, repository_id: str) -> Repository:
        """Return one repository belonging to this project."""
        repo = self._repo.find_repository(repository_id)
        if repo is None or repo.project_id != project_id:
            raise RepositoryNotFound("There is no such repository in this project.")
        return repo

    def list_open_issues(self, repo: Repository) -> list[GitHubIssue]:
        """Fetch all open issues (excluding pull requests) for a repository."""
        token = decrypt_token(repo.encrypted_token, self._secrets_key)
        fetcher = getattr(self._client, "fetch_open_issues", None)
        if fetcher is None:
            return []
        return list(fetcher(repo.owner, repo.name, token))

    def delete_repository(self, repository_id: str) -> None:
        """Remove a repository and its linked pull requests."""
        if not self._repo.delete_repository(repository_id):
            raise RepositoryNotFound("There is no such repository. It may be in another org.")
        logger.info("repository deleted", extra={"repository_id": repository_id})

    def list_ticket_pull_requests(self, ticket_id: str) -> Sequence[PullRequest]:
        """Return PRs linked to a ticket, refreshing any older than one minute."""
        self._tickets.find(ticket_id)
        prs = self._repo.list_pull_requests_for_ticket(ticket_id)
        return [self._sync_if_stale(pr) for pr in prs]

    def link_pull_request(self, ticket_id: str, request: LinkPullRequestRequest) -> PullRequest:
        """Link a pull request to a ticket. Fetches from GitHub before locking the project."""
        found = self._tickets.find(ticket_id)
        ticket = found.ticket
        owner, name, number = parse_pr_url(request["url"])
        repo = self._repo.find_repository_by_slug(ticket.project_id, owner, name)
        if repo is None:
            raise RepositoryNotFound(
                f"Connect repository {owner}/{name} to this project before linking pull requests."
            )
        # Same ticket + same PR number is idempotent.
        for existing in self._repo.list_pull_requests_for_ticket(ticket.id):
            if existing.repository_id == repo.id and existing.number == number:
                return existing
        part_number = derive_part_number(found, ticket.id, ticket.sprint_id)
        slot = (repo.id, ticket.sprint_id or "", part_number, number)
        if ticket.sprint_id is not None:
            self._check_part_slot(slot, request.get("replace"), delete=False)
        # Fetch from GitHub BEFORE acquiring the project row lock.
        token = decrypt_token(repo.encrypted_token, self._secrets_key)
        snap, last_error = self._try_fetch(repo, number, token)
        self._projects.lock(ticket.project_id)
        for existing in self._repo.list_pull_requests_for_ticket(ticket.id):
            if existing.repository_id == repo.id and existing.number == number:
                return existing
        if ticket.sprint_id is not None:
            self._check_part_slot(slot, request.get("replace"), delete=True)
        pr = new_pr(
            (ticket.project_id, repo.id, ticket.id),
            (ticket.sprint_id, part_number, number),
            (owner, name),
            self._now,
        )
        pr = (
            apply_snapshot(pr, snap, self._now)
            if snap is not None
            else replace(pr, last_error=last_error)
        )
        self._repo.add_pull_request(pr, created_by=self._person.id)
        return pr

    def _try_fetch(
        self, repo: Repository, number: int, token: str | None
    ) -> tuple[object | None, str | None]:
        try:
            return self._client.fetch_pull_request(repo.owner, repo.name, number, token), None
        except GitHubError as error:
            return None, error.message

    def _check_part_slot(
        self,
        slot: tuple[str, str, int | None, int],
        allow_replace: bool | None,
        *,
        delete: bool = True,
    ) -> None:
        repository_id, sprint_id, part_number, pr_number = slot
        existing_list = self._repo.list_for_part(repository_id, sprint_id, part_number)
        conflicting = [item for item in existing_list if item.number != pr_number]
        if not conflicting:
            return
        if not allow_replace:
            raise PullRequestAlreadyLinked(
                "This sprint part and repository already have a different pull request. "
                "Pass replace=true to replace it."
            )
        if delete:
            for item in conflicting:
                self._repo.delete_pull_request(item.id)

    def refresh_pull_request(self, pull_request_id: str) -> PullRequest:
        """Fetch latest state from GitHub. Keeps last state if GitHub fails."""
        pr = self._repo.find_pull_request(pull_request_id)
        if pr is None:
            raise PullRequestNotFound("There is no such pull request.")
        repo = self._repo.find_repository(pr.repository_id)
        if repo is None:
            raise RepositoryNotFound("The repository for this pull request was deleted.")
        return self._refresh_with_repo(pr, repo)

    def lookup_commit(self, repository_id: str, sha: str) -> CommitLookup:
        """Find the ticket, pull request and runs associated with a commit SHA."""
        repo = self._repo.find_repository(repository_id)
        if repo is None:
            raise RepositoryNotFound("There is no such repository. It may be in another org.")
        pr = self._repo.find_commit_pr(repository_id, sha)
        runs: tuple[CommitRun, ...] = ()
        if self._runs_by_commit is not None:
            runs = tuple(self._runs_by_commit(self._conn, self._org, repo.project_id, sha))
        ticket_id = pr.ticket_id if pr is not None else (runs[0].ticket_id if runs else None)
        return CommitLookup(
            repository_id=repository_id,
            sha=sha,
            ticket_id=ticket_id,
            pull_request_id=pr.id if pr is not None else None,
            runs=runs,
        )

    def _sync_if_stale(self, pr: PullRequest) -> PullRequest:
        if not pr.is_stale(self._now):
            return pr
        repo = self._repo.find_repository(pr.repository_id)
        if repo is None:
            return pr
        return self._refresh_with_repo(pr, repo)

    def _refresh_with_repo(self, pr: PullRequest, repo: Repository) -> PullRequest:
        token = decrypt_token(repo.encrypted_token, self._secrets_key)
        try:
            snap = self._client.fetch_pull_request(repo.owner, repo.name, pr.number, token)
        except GitHubError as error:
            updated = replace(pr, last_error=error.message)
            self._repo.save_pull_request(updated)
            return updated
        updated = replace(
            pr,
            title=snap.title,
            branch=snap.branch,
            state=snap.state,
            checks_state=snap.checks_state,
            checks_detail=snap.checks_detail,
            head_sha=snap.head_sha,
            commits=snap.commits or pr.commits,
            last_error=None,
            checked_at=self._now,
        )
        self._repo.save_pull_request(updated)
        return updated

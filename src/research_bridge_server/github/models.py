"""Domain models for GitHub repositories, pull requests and checks."""

import re
from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import StrEnum

from research_bridge_server.github.exceptions import InvalidRepositoryAddress

STALE_AFTER = timedelta(minutes=1)

READ_PERMISSIONS: tuple[str, ...] = (
    "contents:read",
    "metadata:read",
    "pull_requests:read",
    "issues:read",
    "commit_statuses:read",
    "actions:read",
)
WRITE_PERMISSIONS: tuple[str, ...] = (*READ_PERMISSIONS, "contents:write")

_REPO_PATH_RE = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")
_GITHUB_REPO_URL_RE = re.compile(
    r"^https?://github\.com/([A-Za-z0-9_.-]+)/([A-Za-z0-9_.-]+?)(?:\.git)?/?$"
)
_GITHUB_PR_URL_RE = re.compile(
    r"^https?://github\.com/([A-Za-z0-9_.-]+)/([A-Za-z0-9_.-]+)/pull/(\d+)(?:/.*)?$"
)


class RepoAccess(StrEnum):
    """What a connected GitHub token may do."""

    NONE = "none"
    READ = "read"
    WRITE = "write"


class PullRequestState(StrEnum):
    """Merge state reported by GitHub."""

    OPEN = "open"
    MERGED = "merged"
    CLOSED = "closed"
    NOT_KNOWN = "not_known"


class ChecksState(StrEnum):
    """Overall check state reported by GitHub. Missing answer is never passed."""

    PASSED = "passed"
    FAILED = "failed"
    RUNNING = "running"
    NOT_KNOWN = "not_known"


@dataclass(frozen=True, slots=True)
class CheckItem:
    """One check run on a pull request."""

    name: str
    state: ChecksState


@dataclass(frozen=True, slots=True)
class Repository:
    """A GitHub repository linked to a project."""

    id: str
    project_id: str
    address: str
    owner: str
    name: str
    access: RepoAccess
    encrypted_token: str | None
    required_permissions: tuple[str, ...]
    created_at: datetime


@dataclass(frozen=True, slots=True)
class PullRequest:
    """A GitHub pull request linked to a ticket and optional sprint part."""

    id: str
    project_id: str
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
    checks_detail: tuple[CheckItem, ...]
    head_sha: str | None
    commits: tuple[str, ...]
    last_error: str | None
    checked_at: datetime | None
    created_at: datetime

    def is_stale(self, now: datetime) -> bool:
        """Return whether the saved GitHub state is missing or older than one minute."""
        if self.checked_at is None:
            return True
        return (now - self.checked_at) > STALE_AFTER

    def age_seconds(self, now: datetime) -> float | None:
        """Return age of the last successful GitHub check in seconds."""
        if self.checked_at is None:
            return None
        return max(0.0, (now - self.checked_at).total_seconds())


@dataclass(frozen=True, slots=True)
class GitHubIssue:
    """An open issue fetched from GitHub (pull requests excluded)."""

    number: int
    title: str
    body: str
    milestone: str | None


@dataclass(frozen=True, slots=True)
class CommitRun:
    """A script run linked to a commit SHA."""

    id: str
    number: int
    state: str
    ticket_id: str | None


@dataclass(frozen=True, slots=True)
class CommitLookup:
    """A commit's linked ticket, pull request and runs."""

    repository_id: str
    sha: str
    ticket_id: str | None
    pull_request_id: str | None
    runs: tuple[CommitRun, ...]


def permissions_for(access: RepoAccess) -> tuple[str, ...]:
    """Return the fine-grained GitHub permissions needed for this access level."""
    if access is RepoAccess.WRITE:
        return WRITE_PERMISSIONS
    return READ_PERMISSIONS


def parse_repo_address(address: str) -> tuple[str, str]:
    """Parse 'owner/repo' or 'https://github.com/owner/repo' into lowercase (owner, name)."""
    cleaned = address.strip()
    url_match = _GITHUB_REPO_URL_RE.match(cleaned)
    if url_match:
        return url_match.group(1).lower(), url_match.group(2).lower()
    if _REPO_PATH_RE.match(cleaned):
        owner, name = cleaned.split("/", 1)
        return owner.lower(), name.removesuffix(".git").lower()
    raise InvalidRepositoryAddress(
        "Use 'owner/repo' or 'https://github.com/owner/repo' as the repository address."
    )


def parse_pr_url(url: str) -> tuple[str, str, int]:
    """Parse 'https://github.com/owner/repo/pull/123' into (owner, name, number)."""
    match = _GITHUB_PR_URL_RE.match(url.strip())
    if not match:
        raise InvalidRepositoryAddress(
            "Use a GitHub pull request URL like 'https://github.com/owner/repo/pull/12'."
        )
    return match.group(1).lower(), match.group(2).lower(), int(match.group(3))

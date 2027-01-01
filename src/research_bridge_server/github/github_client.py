"""All GitHub API knowledge lives here."""

from dataclasses import dataclass
from typing import Any, Protocol

import httpx

from research_bridge_server.github.exceptions import GitHubError
from research_bridge_server.github.github_responses import get_json, get_json_list
from research_bridge_server.github.models import (
    CheckItem,
    ChecksState,
    GitHubIssue,
    PullRequestState,
)

_API_BASE = "https://api.github.com"
_PAGE_SIZE = 100
_MAX_CHECK_PAGES = 10
_FAILED_CONCLUSIONS = frozenset({"failure", "cancelled", "timed_out", "action_required"})
_PASSED_CONCLUSIONS = frozenset({"success", "skipped", "neutral"})


@dataclass(frozen=True, slots=True)
class PullRequestSnapshot:
    """Pull request state fetched from GitHub."""

    number: int
    title: str
    branch: str
    state: PullRequestState
    checks_state: ChecksState
    checks_detail: tuple[CheckItem, ...]
    head_sha: str | None
    commits: tuple[str, ...]


class GitHubClient(Protocol):
    """Port for reading pull requests and issues from GitHub."""

    def fetch_pull_request(
        self, owner: str, name: str, number: int, token: str | None
    ) -> PullRequestSnapshot:
        """Return the pull request state, checks and commits. Raises GitHubError."""
        ...


class HttpGitHubClient:
    """Adapter talking to GitHub's REST API over HTTPS."""

    def __init__(
        self,
        timeout: float = 10.0,
        base_url: str = _API_BASE,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self._timeout = timeout
        self._base_url = base_url.rstrip("/")
        self._transport = transport

    def fetch_pull_request(
        self, owner: str, name: str, number: int, token: str | None
    ) -> PullRequestSnapshot:
        """Fetch a pull request, its check runs and its commit SHAs."""
        headers = _headers(token)
        try:
            with httpx.Client(
                base_url=self._base_url, timeout=self._timeout, transport=self._transport
            ) as client:
                pr_data = get_json(client, f"/repos/{owner}/{name}/pulls/{number}", headers)
                head = pr_data.get("head") or {}
                head_sha = str(head["sha"]) if head.get("sha") else None
                checks_state, checks_detail = _fetch_checks(client, owner, name, head_sha, headers)
                commits = _fetch_commits(client, owner, name, number, headers)
        except httpx.HTTPError as error:
            raise GitHubError("unavailable", "Could not reach GitHub.") from error
        return PullRequestSnapshot(
            number=number,
            title=str(pr_data.get("title") or ""),
            branch=str(head.get("ref") or ""),
            state=_pr_state(pr_data),
            checks_state=checks_state,
            checks_detail=checks_detail,
            head_sha=head_sha,
            commits=commits,
        )

    def fetch_open_issues(self, owner: str, name: str, token: str | None) -> list[GitHubIssue]:
        """Fetch all open issues across all pages, excluding pull requests."""
        headers = _headers(token)
        issues: list[GitHubIssue] = []
        try:
            with httpx.Client(
                base_url=self._base_url, timeout=self._timeout, transport=self._transport
            ) as client:
                for page in range(1, _MAX_CHECK_PAGES + 1):
                    path = (
                        f"/repos/{owner}/{name}/issues?state=open&per_page={_PAGE_SIZE}&page={page}"
                    )
                    batch = get_json_list(client, path, headers)
                    if not batch:
                        break
                    for item in batch:
                        if not isinstance(item, dict) or "pull_request" in item:
                            continue
                        raw_ms = item.get("milestone")
                        ms = str(raw_ms.get("title") or "") if isinstance(raw_ms, dict) else ""
                        issues.append(
                            GitHubIssue(
                                int(item.get("number") or 0),
                                str(item.get("title") or ""),
                                str(item.get("body") or ""),
                                ms or None,
                            )
                        )
                    if len(batch) < _PAGE_SIZE:
                        break
        except httpx.HTTPError as error:
            raise GitHubError("unavailable", "Could not reach GitHub.") from error
        return issues


def summarize_checks(items: list[CheckItem]) -> ChecksState:
    """Roll individual check runs into one state. Missing answer is never passed."""
    if not items:
        return ChecksState.NOT_KNOWN
    states = {item.state for item in items}
    if ChecksState.FAILED in states:
        return ChecksState.FAILED
    if ChecksState.RUNNING in states:
        return ChecksState.RUNNING
    if ChecksState.NOT_KNOWN in states:
        return ChecksState.NOT_KNOWN
    return ChecksState.PASSED


def _headers(token: str | None) -> dict[str, str]:
    headers = {
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    if token:
        headers["Authorization"] = f"Bearer {token}"
    return headers


def _pr_state(pr_data: dict[str, Any]) -> PullRequestState:
    if pr_data.get("merged_at") or pr_data.get("merged"):
        return PullRequestState.MERGED
    raw = str(pr_data.get("state") or "").lower()
    if raw == "open":
        return PullRequestState.OPEN
    if raw == "closed":
        return PullRequestState.CLOSED
    return PullRequestState.NOT_KNOWN


def _fetch_checks(
    client: httpx.Client, owner: str, name: str, sha: str | None, headers: dict[str, str]
) -> tuple[ChecksState, tuple[CheckItem, ...]]:
    if not sha:
        return ChecksState.NOT_KNOWN, ()
    run_items, runs_ok = _fetch_check_runs(client, owner, name, sha, headers)
    status_items, status_ok = _fetch_commit_statuses(client, owner, name, sha, headers)
    action_items, actions_ok = _fetch_workflow_runs(client, owner, name, sha, headers)
    combined = run_items + status_items + action_items
    state = summarize_checks(combined)
    # On private repos fine-grained tokens get 403 on check-runs; Actions runs fill the gap.
    has_runs_source = runs_ok or actions_ok
    if (not has_runs_source or not status_ok) and state is ChecksState.PASSED:
        state = ChecksState.NOT_KNOWN
    return state, tuple(combined)


def _fetch_workflow_runs(
    client: httpx.Client, owner: str, name: str, sha: str, headers: dict[str, str]
) -> tuple[list[CheckItem], bool]:
    path = f"/repos/{owner}/{name}/actions/runs?head_sha={sha}&per_page={_PAGE_SIZE}"
    try:
        data = get_json(client, path, headers)
    except GitHubError:
        return [], False
    raw = data.get("workflow_runs")
    if not isinstance(raw, list):
        return [], False
    items = [_to_check_item(entry) for entry in raw if isinstance(entry, dict)]
    return items, True


def _fetch_check_runs(
    client: httpx.Client, owner: str, name: str, sha: str, headers: dict[str, str]
) -> tuple[list[CheckItem], bool]:
    path = f"/repos/{owner}/{name}/commits/{sha}/check-runs"
    items: list[CheckItem] = []
    for page in range(1, _MAX_CHECK_PAGES + 1):
        try:
            data = get_json(client, f"{path}?per_page={_PAGE_SIZE}&page={page}", headers)
        except GitHubError:
            return items, False
        raw_runs = data.get("check_runs")
        total = data.get("total_count")
        if not isinstance(raw_runs, list) or not isinstance(total, int):
            return items, False
        items += [_to_check_item(entry) for entry in raw_runs if isinstance(entry, dict)]
        if len(items) >= total:
            return items, True
        if not raw_runs:
            break
    return items, False


_STATUS_MAP = {
    "success": ChecksState.PASSED,
    "failure": ChecksState.FAILED,
    "error": ChecksState.FAILED,
    "pending": ChecksState.RUNNING,
}


def _fetch_commit_statuses(
    client: httpx.Client, owner: str, name: str, sha: str, headers: dict[str, str]
) -> tuple[list[CheckItem], bool]:
    path = f"/repos/{owner}/{name}/commits/{sha}/status"
    items: list[CheckItem] = []
    for page in range(1, _MAX_CHECK_PAGES + 1):
        try:
            data = get_json(client, f"{path}?per_page={_PAGE_SIZE}&page={page}", headers)
        except GitHubError:
            return items, False
        raw = data.get("statuses")
        if not isinstance(raw, list):
            return items, False
        items += [_to_status_item(entry) for entry in raw if isinstance(entry, dict)]
        total = data.get("total_count")
        if not isinstance(total, int) or len(items) >= total:
            return items, True
        if not raw:
            break
    return items, False


def _to_status_item(entry: dict[str, Any]) -> CheckItem:
    return CheckItem(
        name=str(entry.get("context") or "status"),
        state=_STATUS_MAP.get(str(entry.get("state") or "").lower(), ChecksState.NOT_KNOWN),
    )


def _to_check_item(entry: dict[str, Any]) -> CheckItem:
    name = str(entry.get("name") or "check")
    status = str(entry.get("status") or "").lower()
    conclusion = str(entry.get("conclusion") or "").lower()
    if status in {"queued", "in_progress"}:
        state = ChecksState.RUNNING
    elif conclusion in _FAILED_CONCLUSIONS:
        state = ChecksState.FAILED
    elif status == "completed" and conclusion in _PASSED_CONCLUSIONS:
        state = ChecksState.PASSED
    else:
        state = ChecksState.NOT_KNOWN
    return CheckItem(name=name, state=state)


def _fetch_commits(
    client: httpx.Client, owner: str, name: str, number: int, headers: dict[str, str]
) -> tuple[str, ...]:
    shas: list[str] = []
    for page in range(1, _MAX_CHECK_PAGES + 1):
        path = f"/repos/{owner}/{name}/pulls/{number}/commits?per_page={_PAGE_SIZE}&page={page}"
        try:
            data = get_json_list(client, path, headers)
        except GitHubError:
            break
        if not data:
            break
        shas.extend(
            str(entry["sha"]) for entry in data if isinstance(entry, dict) and entry.get("sha")
        )
        if len(data) < _PAGE_SIZE:
            break
    return tuple(shas)

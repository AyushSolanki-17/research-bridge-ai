"""All GitHub API knowledge lives here."""

from dataclasses import dataclass
from http import HTTPStatus
from typing import Any, Protocol

import httpx

from research_bridge_server.github.exceptions import GitHubError
from research_bridge_server.github.models import CheckItem, ChecksState, PullRequestState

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
    """Port for reading pull requests from GitHub."""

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
                pr_data = _get_json(client, f"/repos/{owner}/{name}/pulls/{number}", headers)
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


def _get_json(client: httpx.Client, path: str, headers: dict[str, str]) -> dict[str, Any]:
    response = client.get(path, headers=headers)
    _raise_for_status(response)
    data = response.json()
    if not isinstance(data, dict):
        raise GitHubError("unavailable", "GitHub returned an unexpected response.")
    return data


def _raise_for_status(response: httpx.Response) -> None:
    code = response.status_code
    if code == HTTPStatus.UNAUTHORIZED:
        raise GitHubError("auth_refused", "GitHub refused the token. Check that it is valid.")
    if code == HTTPStatus.FORBIDDEN:
        remaining = response.headers.get("X-RateLimit-Remaining", "")
        if remaining == "0":
            raise GitHubError("rate_limited", "GitHub rate limit reached. Try again later.")
        raise GitHubError("auth_refused", "GitHub refused access. Check the token permissions.")
    if code == HTTPStatus.TOO_MANY_REQUESTS:
        raise GitHubError("rate_limited", "GitHub rate limit reached. Try again later.")
    if code == HTTPStatus.NOT_FOUND:
        raise GitHubError("not_found", "GitHub did not find this repository or pull request.")
    if code >= HTTPStatus.BAD_REQUEST:
        raise GitHubError("unavailable", f"GitHub returned HTTP {code}.")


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
    path = f"/repos/{owner}/{name}/commits/{sha}/check-runs"
    items: list[CheckItem] = []
    for page in range(1, _MAX_CHECK_PAGES + 1):
        data = _get_json(client, f"{path}?per_page={_PAGE_SIZE}&page={page}", headers)
        raw_runs = data.get("check_runs")
        total = data.get("total_count")
        if not isinstance(raw_runs, list) or not isinstance(total, int):
            return ChecksState.NOT_KNOWN, tuple(items)
        items += [_to_check_item(entry) for entry in raw_runs if isinstance(entry, dict)]
        if len(items) >= total:
            return summarize_checks(items), tuple(items)
        if not raw_runs:
            break
    # Some checks were not read, so only a failure can be trusted.
    state = summarize_checks(items)
    unread = ChecksState.NOT_KNOWN if state is ChecksState.PASSED else state
    return unread, tuple(items)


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
    response = client.get(f"/repos/{owner}/{name}/pulls/{number}/commits", headers=headers)
    if response.status_code >= HTTPStatus.BAD_REQUEST:
        return ()
    data = response.json()
    if not isinstance(data, list):
        return ()
    return tuple(
        str(entry["sha"]) for entry in data if isinstance(entry, dict) and entry.get("sha")
    )

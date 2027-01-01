"""GitHub Contents API client for reading and committing repository files."""

import base64
from dataclasses import dataclass
from http import HTTPStatus
from typing import Protocol

import httpx

from research_bridge_server.github.exceptions import GitHubError
from research_bridge_server.github.github_responses import get_json, get_json_list

_API_BASE = "https://api.github.com"


@dataclass(frozen=True, slots=True)
class RepoFile:
    """A decoded file read from a GitHub repository."""

    path: str
    content: str
    sha: str


@dataclass(frozen=True, slots=True)
class CommitRequest:
    """Parameters for committing a single file to a branch (never merges)."""

    owner: str
    name: str
    path: str
    branch: str
    content: str
    message: str
    sha: str | None = None


class ContentsReader(Protocol):
    """Port for reading one file of a repository."""

    def read_file(
        self, owner: str, name: str, path: str, *, ref: str = "", token: str | None = None
    ) -> RepoFile:
        """Return the file, or raise GitHubError."""
        ...


class HttpContentsClient:
    """Reads docs/decisions/ and docs/templates/ and commits updates on a branch."""

    def __init__(
        self,
        timeout: float = 10.0,
        base_url: str = _API_BASE,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self._timeout = timeout
        self._base_url = base_url.rstrip("/")
        self._transport = transport

    def list_dir(
        self, owner: str, name: str, path: str, *, ref: str = "", token: str | None = None
    ) -> list[str]:
        """List file paths inside a directory of the repository."""
        query = f"?ref={ref}" if ref else ""
        try:
            with httpx.Client(
                base_url=self._base_url, timeout=self._timeout, transport=self._transport
            ) as client:
                items = get_json_list(
                    client,
                    f"/repos/{owner}/{name}/contents/{path.strip('/')}{query}",
                    _headers(token),
                )
        except httpx.HTTPError as error:
            raise GitHubError("unavailable", "Could not reach GitHub.") from error
        return [
            str(entry["path"])
            for entry in items
            if isinstance(entry, dict) and entry.get("type") == "file" and entry.get("path")
        ]

    def read_file(
        self, owner: str, name: str, path: str, *, ref: str = "", token: str | None = None
    ) -> RepoFile:
        """Read and base64-decode a single text file from the repository."""
        query = f"?ref={ref}" if ref else ""
        try:
            with httpx.Client(
                base_url=self._base_url, timeout=self._timeout, transport=self._transport
            ) as client:
                data = get_json(
                    client,
                    f"/repos/{owner}/{name}/contents/{path.strip('/')}{query}",
                    _headers(token),
                )
        except httpx.HTTPError as error:
            raise GitHubError("unavailable", "Could not reach GitHub.") from error
        raw_b64 = str(data.get("content") or "").replace("\n", "")
        decoded = base64.b64decode(raw_b64).decode("utf-8", errors="replace") if raw_b64 else ""
        return RepoFile(path=path, content=decoded, sha=str(data.get("sha") or ""))

    def commit_file(self, req: CommitRequest, *, token: str) -> str:
        """Write one commit updating a file on `req.branch`. Never merges."""
        payload: dict[str, object] = {
            "message": req.message,
            "content": base64.b64encode(req.content.encode("utf-8")).decode("ascii"),
            "branch": req.branch,
        }
        if req.sha:
            payload["sha"] = req.sha
        try:
            with httpx.Client(
                base_url=self._base_url, timeout=self._timeout, transport=self._transport
            ) as client:
                resp = client.put(
                    f"/repos/{req.owner}/{req.name}/contents/{req.path.strip('/')}",
                    headers=_headers(token),
                    json=payload,
                )
        except httpx.HTTPError as error:
            raise GitHubError("unavailable", "Could not reach GitHub.") from error
        if resp.status_code >= HTTPStatus.BAD_REQUEST:
            raise GitHubError("unavailable", f"GitHub refused commit with HTTP {resp.status_code}.")
        try:
            body = resp.json()
        except ValueError as error:
            raise GitHubError("unavailable", "GitHub returned invalid JSON.") from error
        commit = body.get("commit") if isinstance(body, dict) else {}
        return str(commit.get("sha") or "") if isinstance(commit, dict) else ""


def _headers(token: str | None) -> dict[str, str]:
    headers = {
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    if token:
        headers["Authorization"] = f"Bearer {token}"
    return headers

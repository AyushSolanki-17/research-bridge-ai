"""Reads GitHub's answers and names what went wrong."""

from http import HTTPStatus
from typing import Any

import httpx

from research_bridge_server.github.exceptions import GitHubError


def get_json(client: httpx.Client, path: str, headers: dict[str, str]) -> dict[str, Any]:
    """Return an answer that is one object."""
    response = client.get(path, headers=headers)
    raise_for_status(response)
    try:
        data = response.json()
    except ValueError as error:
        raise GitHubError("unavailable", "GitHub returned an invalid JSON response.") from error
    if not isinstance(data, dict):
        raise GitHubError("unavailable", "GitHub returned an unexpected response.")
    return data


def get_json_list(client: httpx.Client, path: str, headers: dict[str, str]) -> list[Any]:
    """Return an answer that is a list."""
    response = client.get(path, headers=headers)
    raise_for_status(response)
    try:
        data = response.json()
    except ValueError as error:
        raise GitHubError("unavailable", "GitHub returned an invalid JSON response.") from error
    if not isinstance(data, list):
        raise GitHubError("unavailable", "GitHub returned an unexpected response.")
    return data


def raise_for_status(response: httpx.Response) -> None:
    """Turn a refusal, a limit or an outage into a GitHubError."""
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

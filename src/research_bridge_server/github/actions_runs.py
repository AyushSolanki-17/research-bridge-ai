"""Reads GitHub Actions workflow runs and turns one run into a check."""

from typing import Any

import httpx

from research_bridge_server.github.exceptions import GitHubError
from research_bridge_server.github.github_responses import get_json
from research_bridge_server.github.models import CheckItem, ChecksState

_FAILED_CONCLUSIONS = frozenset({"failure", "cancelled", "timed_out", "action_required"})
_PASSED_CONCLUSIONS = frozenset({"success", "skipped", "neutral"})
_PAGE_SIZE = 100
_MAX_PAGES = 10


def to_check_item(entry: dict[str, Any]) -> CheckItem:
    """Return one check run or workflow run as a check. An unknown answer is never passed."""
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


def fetch_workflow_runs(
    client: httpx.Client, owner: str, name: str, sha: str, headers: dict[str, str]
) -> tuple[list[CheckItem], bool]:
    """Return the newest run of each workflow for a commit, and whether all runs were read."""
    path = f"/repos/{owner}/{name}/actions/runs?head_sha={sha}&per_page={_PAGE_SIZE}"
    newest: dict[tuple[object, object], CheckItem] = {}
    read = 0
    for page in range(1, _MAX_PAGES + 1):
        try:
            data = get_json(client, f"{path}&page={page}", headers)
        except GitHubError:
            break
        raw = data.get("workflow_runs")
        if not isinstance(raw, list):
            break
        for entry in raw:
            if isinstance(entry, dict):
                # GitHub lists the newest first. An older run that was replaced does not count.
                workflow = entry.get("workflow_id") or entry.get("name")
                newest.setdefault((workflow, entry.get("event")), to_check_item(entry))
        read += len(raw)
        total = data.get("total_count")
        if not isinstance(total, int) or read >= total:
            return list(newest.values()), True
        if not raw:
            break
    return list(newest.values()), False

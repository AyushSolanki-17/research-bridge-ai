"""Small pure builders for pull request records."""

from dataclasses import replace
from datetime import datetime
from uuid import uuid4

from research_bridge_server.github.github_client import PullRequestSnapshot
from research_bridge_server.github.models import ChecksState, PullRequest, PullRequestState
from research_bridge_server.sprints.models import part_of_ticket


def derive_part_number(found: object, ticket_id: str, sprint_id: str | None) -> int | None:
    """Return the fixed sprint part number for a ticket, or None outside a sprint."""
    if sprint_id is None:
        return None
    graph = getattr(found, "graph", None)
    sprint = graph.sprints.get(sprint_id) if graph is not None else None
    if sprint is None or not sprint.parts:
        return 1
    return part_of_ticket(sprint.parts, ticket_id) or 1


def new_pr(
    ids: tuple[str, str, str],
    slot: tuple[str | None, int | None, int],
    repo_slug: tuple[str, str],
    now: datetime,
) -> PullRequest:
    """Construct a fresh PullRequest record before GitHub sync."""
    project_id, repository_id, ticket_id = ids
    sprint_id, part_number, number = slot
    owner, name = repo_slug
    return PullRequest(
        id=str(uuid4()),
        project_id=project_id,
        repository_id=repository_id,
        ticket_id=ticket_id,
        sprint_id=sprint_id,
        part_number=part_number,
        number=number,
        url=f"https://github.com/{owner}/{name}/pull/{number}",
        title="",
        branch="",
        state=PullRequestState.NOT_KNOWN,
        checks_state=ChecksState.NOT_KNOWN,
        checks_detail=(),
        head_sha=None,
        commits=(),
        last_error=None,
        checked_at=None,
        created_at=now,
    )


def apply_snapshot(pr: PullRequest, snap: object, now: datetime) -> PullRequest:
    """Copy fields from a PullRequestSnapshot onto a PullRequest record."""
    if not isinstance(snap, PullRequestSnapshot):
        return pr
    return replace(
        pr,
        title=snap.title,
        branch=snap.branch,
        state=snap.state,
        checks_state=snap.checks_state,
        checks_detail=snap.checks_detail,
        head_sha=snap.head_sha,
        commits=snap.commits,
        last_error=None,
        checked_at=now,
    )

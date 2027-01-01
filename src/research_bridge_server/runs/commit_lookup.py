"""Finds runs recorded against a commit SHA."""

from collections.abc import Sequence

from sqlalchemy import Connection

from research_bridge_server.github.models import CommitRun
from research_bridge_server.runs.commit_repository import CommitRunRepository


def runs_for_commit(
    connection: Connection, organization_id: str, project_id: str, sha: str
) -> Sequence[CommitRun]:
    """Return all runs in a project recorded with this commit SHA."""
    return CommitRunRepository(connection, organization_id).list_by_commit(project_id, sha)

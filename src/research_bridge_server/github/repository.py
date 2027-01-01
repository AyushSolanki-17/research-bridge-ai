"""Reads and writes GitHub repositories and pull requests."""

from collections.abc import Sequence
from datetime import datetime
from typing import Any

from sqlalchemy import Connection, Row, delete, insert, select, update
from sqlalchemy.exc import IntegrityError

from research_bridge_server.database.tables.github import pull_requests_table, repositories_table
from research_bridge_server.github.models import (
    CheckItem,
    ChecksState,
    PullRequest,
    PullRequestState,
    RepoAccess,
    Repository,
)


class GitHubRepository:
    """Repository of GitHub links for one organization."""

    def __init__(self, connection: Connection, organization_id: str) -> None:
        self._conn = connection
        self._org = organization_id

    def list_repositories(self, project_id: str) -> Sequence[Repository]:
        """Return repositories connected to a project."""
        rows = self._conn.execute(
            select(repositories_table)
            .where(repositories_table.c.organization_id == self._org)
            .where(repositories_table.c.project_id == project_id)
            .order_by(repositories_table.c.created_at, repositories_table.c.name)
        )
        return [_to_repository(row) for row in rows]

    def find_repository(self, repository_id: str) -> Repository | None:
        """Return one repository, or None."""
        row = self._conn.execute(
            select(repositories_table)
            .where(repositories_table.c.organization_id == self._org)
            .where(repositories_table.c.id == repository_id)
        ).first()
        return _to_repository(row) if row is not None else None

    def find_repository_by_slug(self, project_id: str, owner: str, name: str) -> Repository | None:
        """Return a repository matching owner/name in this project."""
        row = self._conn.execute(
            select(repositories_table)
            .where(repositories_table.c.organization_id == self._org)
            .where(repositories_table.c.project_id == project_id)
            .where(repositories_table.c.owner == owner)
            .where(repositories_table.c.name == name)
        ).first()
        return _to_repository(row) if row is not None else None

    def add_repository(self, repo: Repository, created_by: str) -> bool:
        """Insert a repository. Returns False if owner/name already exists in project."""
        try:
            with self._conn.begin_nested():
                self._conn.execute(
                    insert(repositories_table).values(
                        id=repo.id,
                        organization_id=self._org,
                        project_id=repo.project_id,
                        address=repo.address,
                        owner=repo.owner,
                        name=repo.name,
                        access=repo.access.value,
                        encrypted_token=repo.encrypted_token,
                        required_permissions=list(repo.required_permissions),
                        created_by=created_by,
                        created_at=repo.created_at,
                    )
                )
        except IntegrityError:
            return False
        return True

    def delete_repository(self, repository_id: str) -> bool:
        """Delete a repository and its linked pull requests."""
        result = self._conn.execute(
            delete(repositories_table)
            .where(repositories_table.c.organization_id == self._org)
            .where(repositories_table.c.id == repository_id)
        )
        return result.rowcount > 0

    def list_pull_requests_for_ticket(self, ticket_id: str) -> Sequence[PullRequest]:
        """Return pull requests linked to a ticket."""
        rows = self._conn.execute(
            select(pull_requests_table)
            .where(pull_requests_table.c.organization_id == self._org)
            .where(pull_requests_table.c.ticket_id == ticket_id)
            .order_by(pull_requests_table.c.created_at)
        )
        return [_to_pr(row) for row in rows]

    def list_pull_requests_for_repo(self, repository_id: str) -> Sequence[PullRequest]:
        """Return pull requests belonging to one repository."""
        rows = self._conn.execute(
            select(pull_requests_table)
            .where(pull_requests_table.c.organization_id == self._org)
            .where(pull_requests_table.c.repository_id == repository_id)
        )
        return [_to_pr(row) for row in rows]

    def find_pull_request(self, pull_request_id: str) -> PullRequest | None:
        """Return one pull request, or None."""
        row = self._conn.execute(
            select(pull_requests_table)
            .where(pull_requests_table.c.organization_id == self._org)
            .where(pull_requests_table.c.id == pull_request_id)
        ).first()
        return _to_pr(row) if row is not None else None

    def find_for_part(
        self, repository_id: str, sprint_id: str, part_number: int | None
    ) -> PullRequest | None:
        """Return an existing PR for this repository, sprint and part."""
        query = (
            select(pull_requests_table)
            .where(pull_requests_table.c.organization_id == self._org)
            .where(pull_requests_table.c.repository_id == repository_id)
            .where(pull_requests_table.c.sprint_id == sprint_id)
        )
        if part_number is None:
            query = query.where(pull_requests_table.c.part_number.is_(None))
        else:
            query = query.where(pull_requests_table.c.part_number == part_number)
        row = self._conn.execute(query).first()
        return _to_pr(row) if row is not None else None

    def add_pull_request(self, pr: PullRequest, created_by: str) -> None:
        """Insert a linked pull request."""
        self._conn.execute(
            insert(pull_requests_table).values(
                id=pr.id,
                organization_id=self._org,
                project_id=pr.project_id,
                repository_id=pr.repository_id,
                ticket_id=pr.ticket_id,
                sprint_id=pr.sprint_id,
                part_number=pr.part_number,
                created_by=created_by,
                created_at=pr.created_at,
                **_pr_values(pr),
            )
        )

    def save_pull_request(self, pr: PullRequest) -> None:
        """Update a pull request's synced fields."""
        self._conn.execute(
            update(pull_requests_table)
            .where(pull_requests_table.c.organization_id == self._org)
            .where(pull_requests_table.c.id == pr.id)
            .values(**_pr_values(pr))
        )

    def delete_pull_request(self, pull_request_id: str) -> None:
        """Delete one pull request."""
        self._conn.execute(
            delete(pull_requests_table)
            .where(pull_requests_table.c.organization_id == self._org)
            .where(pull_requests_table.c.id == pull_request_id)
        )

    def find_commit_pr(self, repository_id: str, sha: str) -> PullRequest | None:
        """Find a PR in this repository whose head or commit list matches sha."""
        for pr in self.list_pull_requests_for_repo(repository_id):
            if pr.head_sha == sha or sha in pr.commits:
                return pr
        return None


def _pr_values(pr: PullRequest) -> dict[str, object]:
    return {
        "number": pr.number,
        "url": pr.url,
        "title": pr.title,
        "branch": pr.branch,
        "state": pr.state.value,
        "checks_state": pr.checks_state.value,
        "checks_detail": [
            {"name": item.name, "state": item.state.value} for item in pr.checks_detail
        ],
        "head_sha": pr.head_sha,
        "commits": list(pr.commits),
        "last_error": pr.last_error,
        "checked_at": pr.checked_at,
    }


def _to_repository(row: Row[tuple[Any, ...]]) -> Repository:
    return Repository(
        id=row.id,
        project_id=row.project_id,
        address=row.address,
        owner=row.owner,
        name=row.name,
        access=RepoAccess(row.access),
        encrypted_token=row.encrypted_token,
        required_permissions=tuple(row.required_permissions or ()),
        created_at=row.created_at,
    )


def _to_pr(row: Row[tuple[Any, ...]]) -> PullRequest:
    detail = tuple(
        CheckItem(name=str(item["name"]), state=ChecksState(str(item["state"])))
        for item in (row.checks_detail or [])
    )
    checked_at: datetime | None = row.checked_at
    return PullRequest(
        id=row.id,
        project_id=row.project_id,
        repository_id=row.repository_id,
        ticket_id=row.ticket_id,
        sprint_id=row.sprint_id,
        part_number=row.part_number,
        number=row.number,
        url=row.url,
        title=row.title,
        branch=row.branch,
        state=PullRequestState(row.state),
        checks_state=ChecksState(row.checks_state),
        checks_detail=detail,
        head_sha=row.head_sha,
        commits=tuple(row.commits or ()),
        last_error=row.last_error,
        checked_at=checked_at,
        created_at=row.created_at,
    )

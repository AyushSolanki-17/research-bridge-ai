"""Syncs MADR files from docs/decisions/ in a connected GitHub repository."""

from pathlib import PurePosixPath

from research_bridge_server.artifacts.decision_records import (
    DecisionRecordService,
    detect_duplicate_adr_numbers,
)
from research_bridge_server.artifacts.dependencies import Artifacts
from research_bridge_server.artifacts.models import Artifact, ArtifactKind, ArtifactState
from research_bridge_server.core.exceptions import ExternalServiceError
from research_bridge_server.github.contents_client import HttpContentsClient
from research_bridge_server.github.dependencies import GitHub
from research_bridge_server.github.exceptions import GitHubError
from research_bridge_server.github.models import Repository
from research_bridge_server.github.secrets import decrypt_token


def sync_project_decision_records(
    project_id: str,
    repository_id: str | None,
    services: tuple[DecisionRecordService, Artifacts, GitHub],
    github_env: tuple[str, HttpContentsClient | None],
) -> dict[str, object]:
    """Read docs/decisions/*.md from GitHub (if given) and report duplicate MADR numbers."""
    records, artifacts, github = services
    existing = records.list_for_project(project_id)
    by_address = {item.address: item for item in existing if item.address}
    created = updated = 0
    changed_accepted: list[str] = []
    all_paths = list(by_address)
    if repository_id:
        created, updated, changed_accepted, repo_paths = _sync_from_github(
            project_id, repository_id, github_env, (artifacts, github), by_address
        )
        all_paths = sorted(set(all_paths) | set(repo_paths))
    dups = detect_duplicate_adr_numbers(all_paths)
    return {
        "count": len(records.list_for_project(project_id)),
        "created": created,
        "updated": updated,
        "changed_on_github": changed_accepted,
        "duplicate_numbers": {str(num): paths for num, paths in dups.items()},
    }


def _sync_from_github(
    project_id: str,
    repository_id: str,
    github_env: tuple[str, HttpContentsClient | None],
    clients: tuple[Artifacts, GitHub],
    by_address: dict[str, Artifact],
) -> tuple[int, int, list[str], list[str]]:
    secrets_key, injected_client = github_env
    artifacts, github = clients
    repo = github.get_repository(project_id, repository_id)
    token = decrypt_token(repo.encrypted_token, secrets_key)
    client = injected_client or HttpContentsClient()
    try:
        paths = [
            p
            for p in client.list_dir(repo.owner, repo.name, "docs/decisions", token=token)
            if p.endswith(".md")
        ]
    except GitHubError as error:
        raise ExternalServiceError(error.message) from error
    return _apply_repo_files(project_id, client, (repo, token), (artifacts, by_address), paths)


def _apply_repo_files(
    project_id: str,
    client: HttpContentsClient,
    repo_info: tuple[Repository, str | None],
    store_info: tuple[Artifacts, dict[str, Artifact]],
    paths: list[str],
) -> tuple[int, int, list[str], list[str]]:
    created = updated = 0
    changed_accepted: list[str] = []
    for path in paths:
        outcome = _sync_one_file(project_id, client, repo_info, store_info, path)
        if outcome == "created":
            created += 1
        elif outcome == "updated":
            updated += 1
        elif outcome == "changed_accepted":
            changed_accepted.append(path)
    return created, updated, changed_accepted, paths


def _sync_one_file(
    project_id: str,
    client: HttpContentsClient,
    repo_info: tuple[Repository, str | None],
    store_info: tuple[Artifacts, dict[str, Artifact]],
    path: str,
) -> str:
    repo, token = repo_info
    artifacts, by_address = store_info
    try:
        fetched = client.read_file(repo.owner, repo.name, path, token=token)
    except GitHubError as error:
        raise ExternalServiceError(error.message) from error
    current = by_address.get(path)
    if current is None:
        artifacts.create(
            project_id,
            {
                "name": PurePosixPath(path).stem,
                "kind": ArtifactKind.DECISION_RECORD,
                "address": path,
                "content": fetched.content,
                "last_seen_commit": fetched.sha,
            },
            made_by="github",
            state=ArtifactState.PROPOSED,
        )
        return "created"
    if current.last_seen_commit == fetched.sha:
        return "unchanged"
    if current.state is ArtifactState.ACCEPTED:
        return "changed_accepted"
    artifacts.add_version(
        current.id,
        {"content": fetched.content, "commit_sha": fetched.sha, "note": "From GitHub"},
    )
    return "updated"

"""Syncs MADR files from docs/decisions/ in a connected GitHub repository."""

from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import PurePosixPath

from research_bridge_server.artifacts.decision_records import (
    DecisionRecordService,
    detect_duplicate_adr_numbers,
    parse_adr_number,
)
from research_bridge_server.artifacts.dependencies import Artifacts
from research_bridge_server.artifacts.models import Artifact, ArtifactKind, ArtifactState
from research_bridge_server.core.exceptions import ExternalServiceError, InvalidInputError
from research_bridge_server.github.contents_client import HttpContentsClient
from research_bridge_server.github.dependencies import GitHub
from research_bridge_server.github.exceptions import GitHubError
from research_bridge_server.github.models import Repository
from research_bridge_server.github.secrets import decrypt_token

_FOLDER = "docs/decisions"


@dataclass(slots=True)
class _Outcome:
    paths: list[str]
    created: int = 0
    updated: int = 0
    changed_accepted: list[str] = field(default_factory=list)
    not_read: list[str] = field(default_factory=list)


def sync_project_decision_records(
    project_id: str,
    repository_id: str | None,
    services: tuple[DecisionRecordService, Artifacts, GitHub],
    github_env: tuple[str, HttpContentsClient | None],
) -> dict[str, object]:
    """Read docs/decisions/*.md from GitHub (if given) and report duplicate MADR numbers."""
    records, artifacts, github = services
    existing = records.list_for_project(project_id)
    outcome = _Outcome(paths=[])
    if repository_id:
        outcome = _sync_from_github(
            project_id, repository_id, github_env, (records, artifacts, github)
        )
    all_paths = sorted({item.address for item in existing if item.address} | set(outcome.paths))
    dups = detect_duplicate_adr_numbers(all_paths)
    return {
        "count": len(records.list_for_project(project_id)),
        "created": outcome.created,
        "updated": outcome.updated,
        "changed_on_github": outcome.changed_accepted,
        "not_read": outcome.not_read,
        "duplicate_numbers": {str(num): paths for num, paths in dups.items()},
    }


def _sync_from_github(
    project_id: str,
    repository_id: str,
    github_env: tuple[str, HttpContentsClient | None],
    services: tuple[DecisionRecordService, Artifacts, GitHub],
) -> _Outcome:
    secrets_key, injected_client = github_env
    records, artifacts, github = services
    repo = github.get_repository(project_id, repository_id)
    token = decrypt_token(repo.encrypted_token, secrets_key)
    client = injected_client or HttpContentsClient()
    paths = [p for p in _list_records(client, repo, token) if parse_adr_number(p) is not None]
    return _apply_repo_files(project_id, client, (repo, token), (artifacts, records), paths)


def _list_records(client: HttpContentsClient, repo: Repository, token: str | None) -> list[str]:
    try:
        try:
            return client.list_dir(repo.owner, repo.name, _FOLDER, token=token)
        except GitHubError as error:
            if error.kind != "not_found":
                raise
            # A repository without the folder has no records. A lost repository fails here.
            client.list_dir(repo.owner, repo.name, "", token=token)
            return []
    except GitHubError as error:
        raise ExternalServiceError(error.message) from error


def _apply_repo_files(
    project_id: str,
    client: HttpContentsClient,
    repo_info: tuple[Repository, str | None],
    store_info: tuple[Artifacts, DecisionRecordService],
    paths: list[str],
) -> _Outcome:
    outcome = _Outcome(paths=paths)
    for path in paths:
        try:
            result = _sync_one_file(project_id, client, repo_info, store_info, path)
        except InvalidInputError as error:
            outcome.not_read.append(f"{path}: {error}")
            continue
        if result == "created":
            outcome.created += 1
        elif result == "updated":
            outcome.updated += 1
        elif result == "changed_accepted":
            outcome.changed_accepted.append(path)
    return outcome


def _sync_one_file(
    project_id: str,
    client: HttpContentsClient,
    repo_info: tuple[Repository, str | None],
    store_info: tuple[Artifacts, DecisionRecordService],
    path: str,
) -> str:
    repo, token = repo_info
    artifacts, records = store_info
    try:
        fetched = client.read_file(repo.owner, repo.name, path, token=token)
    except GitHubError as error:
        raise ExternalServiceError(error.message) from error
    origin = f"From {repo.owner}/{repo.name}"
    current = _record_of(records.list_for_project(project_id), path, origin)
    if current is None:
        artifacts.create(
            project_id,
            {
                "name": PurePosixPath(path).stem,
                "kind": ArtifactKind.DECISION_RECORD,
                "address": path,
                "content": fetched.content,
                "last_seen_commit": fetched.sha,
                "note": origin,
            },
            made_by="github",
            state=ArtifactState.PROPOSED,
        )
        return "created"
    _, saved = artifacts.get_content(current.id, current.version)
    if saved == fetched.content.encode():
        return "unchanged"
    if current.state is ArtifactState.ACCEPTED:
        return "changed_accepted"
    artifacts.add_version(
        current.id, {"content": fetched.content, "commit_sha": fetched.sha, "note": origin}
    )
    records.propose_again(current.id)
    return "updated"


def _record_of(records: Sequence[Artifact], path: str, origin: str) -> Artifact | None:
    """Return the record of this file in this repository, or one saved here for that path."""
    at_path = [item for item in records if item.address == path]
    sources = {
        item.id: {v.note for v in item.versions if v.note.startswith("From ")} for item in at_path
    }
    own = [item for item in at_path if origin in sources[item.id]]
    unclaimed = [item for item in at_path if not sources[item.id]]
    return next(iter(own or unclaimed), None)

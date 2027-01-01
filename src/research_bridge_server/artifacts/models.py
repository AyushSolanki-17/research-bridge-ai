"""Domain models for artifacts and their versions."""

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum


class ArtifactKind(StrEnum):
    """What kind of document or file an artifact is."""

    DECISION_RECORD = "decision_record"
    SPEC = "spec"
    REPORT = "report"
    DIAGRAM = "diagram"
    GUIDE = "guide"
    OTHER = "other"


class ArtifactLocation(StrEnum):
    """Where the original artifact lives."""

    HERE = "here"
    GITHUB = "github"
    LINK = "link"


class ArtifactState(StrEnum):
    """Review state of an artifact."""

    PROPOSED = "proposed"
    ACCEPTED = "accepted"
    REFUSED = "refused"
    REPLACED = "replaced"


@dataclass(frozen=True, slots=True)
class ArtifactLinks:
    """IDs of related work items."""

    tickets: tuple[str, ...] = ()
    runs: tuple[str, ...] = ()
    claims: tuple[str, ...] = ()
    decisions: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class ArtifactVersion:
    """One saved version of an artifact."""

    id: str
    artifact_id: str
    number: int
    content_hash: str | None
    content_type: str
    filename: str
    size_bytes: int
    commit_sha: str | None
    made_by: str
    note: str
    created_at: datetime


@dataclass(frozen=True, slots=True)
class Artifact:
    """A versioned artifact with metadata, links and review state."""

    id: str
    project_id: str
    name: str
    kind: ArtifactKind
    lives_in: ArtifactLocation
    address: str
    made_by: str
    state: ArtifactState
    version: int
    versions: tuple[ArtifactVersion, ...]
    last_seen_commit: str | None
    described_paths: tuple[str, ...]
    links: ArtifactLinks
    missing_parts: tuple[str, ...]
    may_be_outdated: bool = False
    replaced_by_id: str | None = None
    replaces_id: str | None = None
    review_comment: str = ""
    created_at: datetime | None = None
    updated_at: datetime | None = None


def check_guide_outdated(
    described_paths: tuple[str, ...], guide_address: str, changed_files: set[str]
) -> bool:
    """Return True if changed code overlaps described_paths without touching the guide itself."""
    if not described_paths or not changed_files:
        return False
    if guide_address and guide_address in changed_files:
        return False
    for path in changed_files:
        for prefix in described_paths:
            cleaned = prefix.strip()
            if cleaned and (path == cleaned or path.startswith(cleaned.rstrip("/") + "/")):
                return True
    return False

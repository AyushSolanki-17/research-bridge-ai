"""Small builders turning requests and stored blobs into artifact models."""

from dataclasses import dataclass
from datetime import datetime
from uuid import uuid4

from research_bridge_server.artifacts.models import (
    Artifact,
    ArtifactLinks,
    ArtifactLocation,
    ArtifactState,
    ArtifactVersion,
)
from research_bridge_server.artifacts.schemas import ArtifactLinksRequest, CreateArtifactRequest


@dataclass(frozen=True, slots=True)
class ContentInput:
    """Raw content input passed to the file store."""

    content: str
    content_type: str
    filename: str
    commit_sha: str | None
    note: str
    content_base64: str | None = None


@dataclass(frozen=True, slots=True)
class StoredContent:
    """Result of validating and storing an artifact's content."""

    digest: str | None
    size: int
    missing: tuple[str, ...]
    content_type: str
    filename: str
    commit_sha: str | None
    note: str


def build_artifact(
    identity: tuple[str, str, str],
    new: CreateArtifactRequest,
    initial: tuple[ArtifactVersion, StoredContent],
    meta: tuple[str, ArtifactState, datetime],
) -> Artifact:
    """Construct a new Artifact domain object."""
    artifact_id, project_id, name = identity
    version, stored = initial
    made_by, state, now = meta
    return Artifact(
        id=artifact_id,
        project_id=project_id,
        name=name,
        kind=new["kind"],
        lives_in=new.get("lives_in", ArtifactLocation.HERE),
        address=new.get("address", "").strip(),
        made_by=made_by,
        state=state,
        version=1,
        versions=(version,),
        last_seen_commit=new.get("last_seen_commit"),
        described_paths=tuple(new.get("described_paths", [])),
        links=to_links(new.get("links")),
        missing_parts=stored.missing,
        created_at=now,
        updated_at=now,
    )


def build_version(
    artifact_id: str, number: int, stored: StoredContent, made_by: str, now: datetime
) -> ArtifactVersion:
    """Construct a new ArtifactVersion domain object."""
    return ArtifactVersion(
        id=str(uuid4()),
        artifact_id=artifact_id,
        number=number,
        content_hash=stored.digest,
        content_type=stored.content_type,
        filename=stored.filename,
        size_bytes=stored.size,
        commit_sha=stored.commit_sha,
        made_by=made_by,
        note=stored.note,
        created_at=now,
    )


def to_links(payload: ArtifactLinksRequest | None) -> ArtifactLinks:
    """Convert an optional link payload into an ArtifactLinks value."""
    if not payload:
        return ArtifactLinks()
    return ArtifactLinks(
        tickets=tuple(payload.get("tickets") or ()),
        runs=tuple(payload.get("runs") or ()),
        claims=tuple(payload.get("claims") or ()),
        decisions=tuple(payload.get("decisions") or ()),
    )

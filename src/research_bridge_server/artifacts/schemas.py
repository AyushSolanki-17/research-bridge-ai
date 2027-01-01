"""Requests and responses for artifacts."""

from datetime import datetime
from typing import NotRequired, TypedDict

from pydantic import BaseModel, with_config

from research_bridge_server.artifacts.models import (
    Artifact,
    ArtifactKind,
    ArtifactLinks,
    ArtifactLocation,
    ArtifactState,
    ArtifactVersion,
)
from research_bridge_server.core.schemas import STRICT


@with_config(STRICT)
class ArtifactLinksRequest(TypedDict, total=False):
    """Linked record IDs."""

    tickets: list[str]
    runs: list[str]
    claims: list[str]
    decisions: list[str]


@with_config(STRICT)
class CreateArtifactRequest(TypedDict):
    """Create a new artifact (here, on github, or behind a link)."""

    name: str
    kind: ArtifactKind
    lives_in: NotRequired[ArtifactLocation]
    address: NotRequired[str]
    content: NotRequired[str]
    content_base64: NotRequired[str]
    content_type: NotRequired[str]
    filename: NotRequired[str]
    last_seen_commit: NotRequired[str | None]
    described_paths: NotRequired[list[str]]
    links: NotRequired[ArtifactLinksRequest]
    note: NotRequired[str]


@with_config(STRICT)
class UpdateArtifactRequest(TypedDict, total=False):
    """Update metadata or links of an artifact."""

    name: str
    kind: ArtifactKind
    address: str
    last_seen_commit: str | None
    described_paths: list[str]
    links: ArtifactLinksRequest


@with_config(STRICT)
class AddVersionRequest(TypedDict):
    """Save a new version of an artifact."""

    content: NotRequired[str]
    content_base64: NotRequired[str]
    content_type: NotRequired[str]
    filename: NotRequired[str]
    commit_sha: NotRequired[str | None]
    note: NotRequired[str]


@with_config(STRICT)
class ReviewArtifactRequest(TypedDict, total=False):
    """Optional comment when accepting or refusing an artifact."""

    comment: str


class ArtifactLinksResponse(BaseModel):
    """IDs of related tickets, runs, claims and decisions."""

    tickets: list[str]
    runs: list[str]
    claims: list[str]
    decisions: list[str]

    @classmethod
    def of(cls, links: ArtifactLinks) -> "ArtifactLinksResponse":
        """Build the answer."""
        return cls(
            tickets=list(links.tickets),
            runs=list(links.runs),
            claims=list(links.claims),
            decisions=list(links.decisions),
        )


class ArtifactVersionResponse(BaseModel):
    """Metadata of one saved version."""

    number: int
    content_hash: str | None
    content_type: str
    filename: str
    size_bytes: int
    commit_sha: str | None
    made_by: str
    note: str
    created_at: datetime

    @classmethod
    def of(cls, version: ArtifactVersion) -> "ArtifactVersionResponse":
        """Build the answer."""
        return cls(
            number=version.number,
            content_hash=version.content_hash,
            content_type=version.content_type,
            filename=version.filename,
            size_bytes=version.size_bytes,
            commit_sha=version.commit_sha,
            made_by=version.made_by,
            note=version.note,
            created_at=version.created_at,
        )


class ArtifactResponse(BaseModel):
    """An artifact as a caller sees it."""

    id: str
    project_id: str
    name: str
    kind: ArtifactKind
    lives_in: ArtifactLocation
    address: str
    made_by: str
    state: ArtifactState
    version: int
    versions: list[ArtifactVersionResponse]
    last_seen_commit: str | None
    described_paths: list[str]
    missing_parts: list[str]
    links: ArtifactLinksResponse
    may_be_outdated: bool
    replaced_by_id: str | None
    replaces_id: str | None
    review_comment: str

    @classmethod
    def of(cls, artifact: Artifact) -> "ArtifactResponse":
        """Build the answer."""
        return cls(
            id=artifact.id,
            project_id=artifact.project_id,
            name=artifact.name,
            kind=artifact.kind,
            lives_in=artifact.lives_in,
            address=artifact.address,
            made_by=artifact.made_by,
            state=artifact.state,
            version=artifact.version,
            versions=[ArtifactVersionResponse.of(v) for v in artifact.versions],
            last_seen_commit=artifact.last_seen_commit,
            described_paths=list(artifact.described_paths),
            missing_parts=list(artifact.missing_parts),
            links=ArtifactLinksResponse.of(artifact.links),
            may_be_outdated=artifact.may_be_outdated,
            replaced_by_id=artifact.replaced_by_id,
            replaces_id=artifact.replaces_id,
            review_comment=artifact.review_comment,
        )


class AcceptDecisionRecordResponse(BaseModel):
    """Result of accepting a decision record."""

    record: ArtifactResponse
    needs_manual_copy: bool
    copy_text: str | None


class ReplaceDecisionRecordResponse(BaseModel):
    """Both records naming each other after replacement."""

    replaced: ArtifactResponse
    replacement: ArtifactResponse

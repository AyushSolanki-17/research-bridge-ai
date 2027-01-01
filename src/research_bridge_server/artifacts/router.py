"""Web routes for versioned artifacts."""

from fastapi import APIRouter, Response, status

from research_bridge_server.artifacts.dependencies import Artifacts
from research_bridge_server.artifacts.models import ArtifactKind
from research_bridge_server.artifacts.schemas import (
    AddVersionRequest,
    ArtifactResponse,
    CreateArtifactRequest,
    ReviewArtifactRequest,
    UpdateArtifactRequest,
)

router = APIRouter(prefix="/api", tags=["artifacts"])


@router.get("/projects/{project_id}/artifacts")
def list_artifacts(
    project_id: str, artifacts: Artifacts, kind: ArtifactKind | None = None
) -> list[ArtifactResponse]:
    """List artifacts in a project, optionally filtered by kind."""
    return [ArtifactResponse.of(item) for item in artifacts.list_for_project(project_id, kind=kind)]


@router.post("/projects/{project_id}/artifacts", status_code=status.HTTP_201_CREATED)
def create_artifact(
    project_id: str, new: CreateArtifactRequest, artifacts: Artifacts
) -> ArtifactResponse:
    """Create a new artifact."""
    return ArtifactResponse.of(artifacts.create(project_id, new))


@router.get("/artifacts/{artifact_id}")
def show_artifact(artifact_id: str, artifacts: Artifacts) -> ArtifactResponse:
    """Return one artifact with its version history and links."""
    return ArtifactResponse.of(artifacts.get(artifact_id))


@router.patch("/artifacts/{artifact_id}")
def update_artifact(
    artifact_id: str, changes: UpdateArtifactRequest, artifacts: Artifacts
) -> ArtifactResponse:
    """Update an artifact's metadata or links."""
    return ArtifactResponse.of(artifacts.update(artifact_id, changes))


@router.post("/artifacts/{artifact_id}/versions", status_code=status.HTTP_201_CREATED)
def add_version(
    artifact_id: str, request: AddVersionRequest, artifacts: Artifacts
) -> ArtifactResponse:
    """Save a new version of an artifact."""
    return ArtifactResponse.of(artifacts.add_version(artifact_id, request))


@router.get("/artifacts/{artifact_id}/versions/{number}/content")
def get_version_content(artifact_id: str, number: int, artifacts: Artifacts) -> Response:
    """Download the stored content of one artifact version."""
    version, data = artifacts.get_content(artifact_id, number)
    return Response(
        content=data,
        media_type=version.content_type,
        # A page opened here would run with the person's session, so it only downloads.
        headers={"X-Content-Type-Options": "nosniff", "Content-Disposition": "attachment"},
    )


@router.post("/artifacts/{artifact_id}/accept")
def accept_artifact(
    artifact_id: str, artifacts: Artifacts, body: ReviewArtifactRequest | None = None
) -> ArtifactResponse:
    """Accept a proposed artifact."""
    comment = body.get("comment", "") if body else ""
    return ArtifactResponse.of(artifacts.accept(artifact_id, comment))


@router.post("/artifacts/{artifact_id}/refuse")
def refuse_artifact(
    artifact_id: str, artifacts: Artifacts, body: ReviewArtifactRequest | None = None
) -> ArtifactResponse:
    """Refuse a proposed artifact."""
    comment = body.get("comment", "") if body else ""
    return ArtifactResponse.of(artifacts.refuse(artifact_id, comment))

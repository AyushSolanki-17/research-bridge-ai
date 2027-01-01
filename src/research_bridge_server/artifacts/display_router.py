"""Web routes for issuing and serving sandboxed artifact view tokens."""

from datetime import datetime

from fastapi import APIRouter, Request, Response

from research_bridge_server.artifacts.dependencies import Artifacts, get_file_service
from research_bridge_server.artifacts.display import (
    VIEW_TOKEN_TTL,
    ViewTokenStore,
    page_for_display,
    safe_display_headers,
)
from research_bridge_server.artifacts.repository import ArtifactRepository
from research_bridge_server.core.config import AppMode
from research_bridge_server.core.dependencies import CurrentPerson, CurrentTime
from research_bridge_server.database.engine import transaction

router = APIRouter(tags=["artifacts"])


def get_view_store(request: Request) -> ViewTokenStore:
    """Return the app's ViewTokenStore, creating it lazily."""
    store: ViewTokenStore | None = getattr(request.app.state, "artifact_view_store", None)
    if store is None:
        store = ViewTokenStore()
        request.app.state.artifact_view_store = store
    return store


@router.post("/api/artifacts/{artifact_id}/versions/{number}/view")
def create_view_address(
    artifact_id: str,
    number: int,
    request: Request,
    artifacts: Artifacts,
    person: CurrentPerson,
    now: CurrentTime,
) -> dict[str, object]:
    """Return a 5-minute sandboxed view address, or download-only info in server mode."""
    artifacts.get_content(artifact_id, number)
    mode: AppMode = getattr(request.app.state, "mode", AppMode.PERSONAL)
    artifacts_url: str | None = getattr(request.app.state, "artifacts_url", None)
    if mode == AppMode.SERVER and not artifacts_url:
        return {
            "address": None,
            "download_only": True,
            "expires_in_seconds": 0,
            "reason": (
                "ARTIFACTS_URL is not configured in server mode. "
                "Only download is available so untrusted pages cannot share the app origin."
            ),
        }
    base = artifacts_url or str(request.base_url).rstrip("/")
    grant = get_view_store(request).issue(
        person.organization_id, artifact_id, number, person.id, now
    )
    return {
        "address": f"{base}/view/{grant.token}",
        "download_only": False,
        "expires_in_seconds": int(VIEW_TOKEN_TTL.total_seconds()),
        "reason": "",
    }


@router.get("/view/{token}")
def serve_view_token(token: str, request: Request) -> Response:
    """Serve one artifact version using a short-lived token and strict sandbox headers."""
    now: datetime = request.app.state.clock()
    grant = get_view_store(request).get(token, now)
    if grant is None:
        return Response(content="View link is invalid or expired.", status_code=404)
    with transaction(request.app.state.engine) as conn:
        version = ArtifactRepository(conn, grant.organization_id).find_version(
            grant.artifact_id, grant.version_number
        )
    if version is None or version.content_hash is None:
        return Response(content="Artifact version not found.", status_code=404)
    data = get_file_service(request).read(version.content_hash)
    if data is None:
        return Response(content="Artifact content missing.", status_code=404)
    public = getattr(request.app.state, "public_address", None)
    app_origin = (
        str(public.origin) if public is not None else "'self' http://127.0.0.1:* http://localhost:*"
    )
    headers = safe_display_headers(app_origin)
    body, media_type = page_for_display(data, version.content_type)
    return Response(
        content=body,
        media_type=media_type,
        headers=headers,
    )

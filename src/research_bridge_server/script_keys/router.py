"""The web addresses of script keys."""

from fastapi import APIRouter, Response

from research_bridge_server.script_keys.dependencies import ScriptKeys
from research_bridge_server.script_keys.schemas import (
    CreatedScriptKeyResponse,
    CreateScriptKeyRequest,
    ScriptKeyResponse,
)

router = APIRouter(prefix="/api", tags=["script-keys"])


@router.get("/projects/{project_id}/script-keys")
def list_script_keys(project_id: str, keys: ScriptKeys) -> list[ScriptKeyResponse]:
    """List active script keys for a project."""
    return [ScriptKeyResponse.of(key) for key in keys.list_all(project_id)]


@router.post("/projects/{project_id}/script-keys", status_code=201)
def create_script_key(
    project_id: str, body: CreateScriptKeyRequest, keys: ScriptKeys
) -> CreatedScriptKeyResponse:
    """Create a script key and return its secret once."""
    created = keys.create(project_id, name=body.name, ends_on=body.ends_on)
    base = ScriptKeyResponse.of(created.key)
    return CreatedScriptKeyResponse(**base.model_dump(), secret=created.secret)


@router.delete("/script-keys/{key_id}", status_code=204)
def cancel_script_key(key_id: str, keys: ScriptKeys) -> Response:
    """Cancel a script key so it stops working immediately."""
    keys.cancel(key_id)
    return Response(status_code=204)

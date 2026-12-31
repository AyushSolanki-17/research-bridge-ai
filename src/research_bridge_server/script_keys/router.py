"""The web addresses of script keys."""

from datetime import date, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Response
from pydantic import BaseModel

from research_bridge_server.core.dependencies import CurrentPerson, CurrentTime, RequestTransaction
from research_bridge_server.projects.router import Projects
from research_bridge_server.script_keys.models import ScriptKey
from research_bridge_server.script_keys.service import ScriptKeyService

router = APIRouter(prefix="/api", tags=["script-keys"])


class NewScriptKeyBody(BaseModel):
    """Input for creating a script key."""

    name: str
    ends_on: date | None = None


class ScriptKeyAnswer(BaseModel):
    """A script key without its secret."""

    id: str
    name: str
    last_four: str
    made_by: str
    made_at: datetime
    ends_on: date
    last_used_at: datetime | None
    last_used_from: str | None

    @classmethod
    def of(cls, key: ScriptKey) -> "ScriptKeyAnswer":
        """Build the answer for a script key."""
        return cls(
            id=key.id,
            name=key.name,
            last_four=key.last_four,
            made_by=key.made_by,
            made_at=key.made_at,
            ends_on=key.ends_on,
            last_used_at=key.last_used_at,
            last_used_from=key.last_used_from,
        )


class CreatedScriptKeyAnswer(ScriptKeyAnswer):
    """Returned once when a script key is created."""

    secret: str


def script_key_service(
    transaction: RequestTransaction,
    person: CurrentPerson,
    now: CurrentTime,
    projects: Projects,
) -> ScriptKeyService:
    """Give a route the script key service for this request."""
    return ScriptKeyService(transaction, person, now, projects)


type ScriptKeys = Annotated[ScriptKeyService, Depends(script_key_service)]


@router.get("/projects/{project_id}/script-keys")
def list_script_keys(project_id: str, keys: ScriptKeys) -> list[ScriptKeyAnswer]:
    """List active script keys for a project."""
    return [ScriptKeyAnswer.of(key) for key in keys.list_all(project_id)]


@router.post("/projects/{project_id}/script-keys", status_code=201)
def create_script_key(
    project_id: str, body: NewScriptKeyBody, keys: ScriptKeys
) -> CreatedScriptKeyAnswer:
    """Create a script key and return its secret once."""
    created = keys.create(project_id, name=body.name, ends_on=body.ends_on)
    base = ScriptKeyAnswer.of(created.key)
    return CreatedScriptKeyAnswer(**base.model_dump(), secret=created.secret)


@router.delete("/script-keys/{key_id}", status_code=204)
def cancel_script_key(key_id: str, keys: ScriptKeys) -> Response:
    """Cancel a script key so it stops working immediately."""
    keys.cancel(key_id)
    return Response(status_code=204)

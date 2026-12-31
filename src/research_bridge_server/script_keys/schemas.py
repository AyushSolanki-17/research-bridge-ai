"""Requests and responses of script keys."""

from datetime import date, datetime

from pydantic import BaseModel

from research_bridge_server.script_keys.models import ScriptKey


class CreateScriptKeyRequest(BaseModel):
    """Input for creating a script key."""

    name: str
    ends_on: date | None = None


class ScriptKeyResponse(BaseModel):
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
    def of(cls, key: ScriptKey) -> "ScriptKeyResponse":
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


class CreatedScriptKeyResponse(ScriptKeyResponse):
    """Returned once when a script key is created."""

    secret: str

"""Gives routes and other areas the service of this folder."""

from typing import Annotated

from fastapi import Depends

from research_bridge_server.core.dependencies import CurrentPerson, CurrentTime, RequestTransaction
from research_bridge_server.projects.dependencies import Projects
from research_bridge_server.script_keys.service import ScriptKeyService


def script_key_service(
    transaction: RequestTransaction,
    person: CurrentPerson,
    now: CurrentTime,
    projects: Projects,
) -> ScriptKeyService:
    """Give a route the script key service for this request."""
    return ScriptKeyService(transaction, person, now, projects)


type ScriptKeys = Annotated[ScriptKeyService, Depends(script_key_service)]

"""The web addresses of agent connections."""

from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response, status

from research_bridge_server.agent_connections.repository import ConnectionRepository
from research_bridge_server.agent_connections.schemas import (
    ConnectionAnswer,
    CreateConnectionBody,
    CreatedConnectionAnswer,
)
from research_bridge_server.agent_connections.service import ConnectionService
from research_bridge_server.agent_connections.setup_text import SetupAgent, build_setup
from research_bridge_server.core.dependencies import CurrentPerson, CurrentTime, RequestTransaction
from research_bridge_server.projects.router import Projects

router = APIRouter(prefix="/api", tags=["agents"])


def _connections(
    transaction: RequestTransaction, person: CurrentPerson, now: CurrentTime, projects: Projects
) -> ConnectionService:
    repository = ConnectionRepository(transaction, person.organization_id)
    return ConnectionService(repository, projects, person, now)


type Connections = Annotated[ConnectionService, Depends(_connections)]


@router.get("/agents/setup")
def get_setup(agent: SetupAgent, request: Request) -> dict[str, str]:
    """Return copy-ready MCP setup command and config snippet for an agent."""
    public = getattr(request.app.state, "public_address", None)
    base_url = str(public.url) if public is not None else str(request.base_url).rstrip("/")
    info = build_setup(agent, f"{base_url}/mcp")
    return {
        "command": info.command,
        "file": info.file,
        "text": info.text,
        "checked_on": info.checked_on,
    }


@router.get("/agents/connections/{connection_id}/test")
def test_connection(connection_id: str, connections: Connections) -> dict[str, object]:
    """Report when the agent using this connection last called, or that it never did."""
    return connections.test(connection_id)


@router.get("/agents/connections")
def list_connections(connections: Connections) -> list[ConnectionAnswer]:
    """List all agent connections for this organization."""
    return [ConnectionAnswer.from_model(item) for item in connections.list_all()]


@router.post("/agents/connections", status_code=status.HTTP_201_CREATED)
def create_connection(
    body: CreateConnectionBody, connections: Connections
) -> CreatedConnectionAnswer:
    """Create a new agent connection token. The token is returned only once."""
    item, token = connections.create(body.name, body.project_ids, body.expires_at)
    base = ConnectionAnswer.from_model(item)
    return CreatedConnectionAnswer(**base.model_dump(), token=token)


@router.delete("/agents/connections/{connection_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_connection(connection_id: str, connections: Connections) -> Response:
    """Revoke an agent connection token."""
    connections.revoke(connection_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)

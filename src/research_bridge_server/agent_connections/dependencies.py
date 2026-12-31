"""Gives routes and other areas the service of this folder."""

from typing import Annotated

from fastapi import Depends

from research_bridge_server.agent_connections.repository import ConnectionRepository
from research_bridge_server.agent_connections.service import ConnectionService
from research_bridge_server.core.dependencies import CurrentPerson, CurrentTime, RequestTransaction
from research_bridge_server.projects.dependencies import Projects


def _connections(
    transaction: RequestTransaction, person: CurrentPerson, now: CurrentTime, projects: Projects
) -> ConnectionService:
    repository = ConnectionRepository(transaction, person.organization_id)
    return ConnectionService(repository, projects, person, now)


type Connections = Annotated[ConnectionService, Depends(_connections)]

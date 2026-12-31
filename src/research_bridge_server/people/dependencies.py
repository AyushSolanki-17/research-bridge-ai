"""Builds the people service for a request."""

from typing import Annotated

from fastapi import Depends, Request

from research_bridge_server.core.dependencies import CurrentTime, RequestTransaction
from research_bridge_server.people.service import PeopleService


def people_service(
    request: Request, transaction: RequestTransaction, now: CurrentTime
) -> PeopleService:
    """Give a route the service, with everyone who must hear when access is reduced."""
    return PeopleService(transaction, now, request.app.state.access_listeners)


type People = Annotated[PeopleService, Depends(people_service)]

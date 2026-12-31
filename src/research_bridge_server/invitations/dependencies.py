"""Gives routes and other areas the service of this folder."""

from typing import Annotated

from fastapi import Depends

from research_bridge_server.core.dependencies import CurrentTime, RequestTransaction
from research_bridge_server.invitations.service import InvitationService


def invitation_service(transaction: RequestTransaction, now: CurrentTime) -> InvitationService:
    """Give a route the service for this request."""
    return InvitationService(transaction, now)


type Invitations = Annotated[InvitationService, Depends(invitation_service)]

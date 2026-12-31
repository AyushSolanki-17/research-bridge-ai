"""The web addresses of invitations."""

from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response

from research_bridge_server.authentication.dependencies import ServerAccounts, password_accounts
from research_bridge_server.authentication.schemas import PersonSummary, SessionAnswer
from research_bridge_server.core.dependencies import CurrentPerson, CurrentTime, RequestTransaction
from research_bridge_server.invitations.schemas import (
    AcceptInvitationInput,
    CreatedInvitationAnswer,
    InvitationAnswer,
    InvitationInput,
    OpenInvitationAnswer,
)
from research_bridge_server.invitations.service import InvitationService
from research_bridge_server.people.models import Role

router = APIRouter(
    prefix="/api/invitations", tags=["people"], dependencies=[Depends(password_accounts)]
)


def invitation_service(transaction: RequestTransaction, now: CurrentTime) -> InvitationService:
    """Give a route the service for this request."""
    return InvitationService(transaction, now)


type Invitations = Annotated[InvitationService, Depends(invitation_service)]


@router.get("")
def list_invitations(person: CurrentPerson, invitations: Invitations) -> list[InvitationAnswer]:
    """List open invitations. Owner only."""
    return [InvitationAnswer.of(item) for item in invitations.list_open(person)]


@router.post("", status_code=201)
def create_invitation(
    body: InvitationInput, request: Request, person: CurrentPerson, invitations: Invitations
) -> CreatedInvitationAnswer:
    """Create a 7-day one-time invitation link. Owner only."""
    created = invitations.create(person, name=body.name, role=body.role)
    # Behind a proxy the request can show another address, so the configured one is used.
    public_address = request.app.state.public_address
    base_url = public_address.url if public_address else str(request.base_url).rstrip("/")
    return CreatedInvitationAnswer(
        **dict(InvitationAnswer.of(created.invitation)),
        token=created.token,
        link=f"{base_url}/invite/{created.token}",
    )


@router.delete("/{invitation_id}", status_code=204)
def cancel_invitation(invitation_id: str, person: CurrentPerson, invitations: Invitations) -> None:
    """Cancel an open invitation. Owner only."""
    invitations.cancel(person, invitation_id)


@router.get("/open/{token}")
def open_invitation(token: str, invitations: Invitations) -> OpenInvitationAnswer:
    """Check an invitation link before accepting it."""
    record = invitations.open(token)
    return OpenInvitationAnswer(
        name=record.name, role=Role(record.role), expires_at=record.expires_at
    )


@router.post("/open/{token}", status_code=201)
def accept_invitation(
    token: str,
    body: AcceptInvitationInput,
    response: Response,
    accounts: ServerAccounts,
    invitations: Invitations,
) -> SessionAnswer:
    """Accept an invitation, create the account and sign in."""
    result = invitations.accept(token, email=body.email, password=body.password)
    accounts.set_session_cookie(response, result.session_token)
    return SessionAnswer(
        mode=accounts.mode, person=PersonSummary.of(result.person), needs_setup=False
    )

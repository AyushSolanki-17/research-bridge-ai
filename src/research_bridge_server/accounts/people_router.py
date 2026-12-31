"""Web routes for people, roles and invitations."""

from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel

from research_bridge_server.accounts.auth import PasswordAccounts
from research_bridge_server.accounts.people_service import PeopleService, Role
from research_bridge_server.accounts.repository import AccountRecord, InvitationRecord
from research_bridge_server.accounts.router import PersonSummary, SessionAnswer
from research_bridge_server.core.dependencies import CurrentPerson, CurrentTime, RequestTransaction
from research_bridge_server.core.exceptions import RefusedByRule
from research_bridge_server.core.schemas import STRICT, Name, Secret

router = APIRouter(prefix="/api", tags=["people"])


class PersonAnswer(BaseModel):
    """A person in the organization. Email is visible only to owners."""

    id: str
    name: str
    email: str | None
    role: Role
    joined_at: datetime
    last_seen_at: datetime | None

    @classmethod
    def of(cls, record: AccountRecord, *, show_email: bool) -> "PersonAnswer":
        """Build a person answer, hiding email from non-owners."""
        return cls(
            id=record.id,
            name=record.name,
            email=record.email if show_email else None,
            role=Role(record.role),
            joined_at=record.joined_at,
            last_seen_at=record.last_seen_at,
        )


class RoleChangeInput(BaseModel):
    """Change a person's role."""

    model_config = STRICT

    role: Role


class InvitationInput(BaseModel):
    """Create a new invitation link."""

    model_config = STRICT

    name: Name
    role: Role = Role.MEMBER


class InvitationAnswer(BaseModel):
    """An open invitation."""

    id: str
    name: str
    role: Role
    created_at: datetime
    expires_at: datetime

    @classmethod
    def of(cls, record: InvitationRecord) -> "InvitationAnswer":
        """Build an invitation list item."""
        return cls(
            id=record.id,
            name=record.name,
            role=Role(record.role),
            created_at=record.created_at,
            expires_at=record.expires_at,
        )


class CreatedInvitationAnswer(InvitationAnswer):
    """A newly created invitation including the one-time link to copy."""

    token: str
    link: str


class OpenInvitationAnswer(BaseModel):
    """What an invited person sees before accepting."""

    name: str
    role: Role
    expires_at: datetime


class AcceptInvitationInput(BaseModel):
    """Details provided when accepting an invitation."""

    model_config = STRICT

    email: Secret
    password: Secret


def _people_service(transaction: RequestTransaction, now: CurrentTime) -> PeopleService:
    return PeopleService(transaction, now)


type Service = Annotated[PeopleService, Depends(_people_service)]


def _require_server_mode(request: Request) -> PasswordAccounts:
    accounts = request.app.state.accounts
    if not isinstance(accounts, PasswordAccounts):
        raise RefusedByRule(
            "People and invitations are only used in server mode. "
            "Set APP_MODE=server and PUBLIC_URL to enable them."
        )
    return accounts


@router.get("/people")
def list_people(
    request: Request,
    person: CurrentPerson,
    service: Service,
) -> list[PersonAnswer]:
    """List people in the organization. Only owners see email addresses."""
    _require_server_mode(request)
    show_email = person.role == Role.OWNER
    return [PersonAnswer.of(item, show_email=show_email) for item in service.list_people(person)]


@router.patch("/people/{person_id}")
def change_role(
    person_id: str,
    body: RoleChangeInput,
    request: Request,
    person: CurrentPerson,
    service: Service,
) -> PersonAnswer:
    """Change a person's role. Owner only."""
    _require_server_mode(request)
    updated = service.change_role(person, person_id, body.role)
    return PersonAnswer.of(updated, show_email=True)


@router.delete("/people/{person_id}", status_code=204)
def remove_person(
    person_id: str,
    request: Request,
    person: CurrentPerson,
    service: Service,
) -> None:
    """Remove a person and end all of their sessions immediately. Owner only."""
    _require_server_mode(request)
    service.remove_person(person, person_id)


@router.get("/invitations")
def list_invitations(
    request: Request,
    person: CurrentPerson,
    service: Service,
) -> list[InvitationAnswer]:
    """List open invitations. Owner only."""
    _require_server_mode(request)
    return [InvitationAnswer.of(item) for item in service.list_invitations(person)]


@router.post("/invitations", status_code=201)
def create_invitation(
    body: InvitationInput,
    request: Request,
    person: CurrentPerson,
    service: Service,
) -> CreatedInvitationAnswer:
    """Create a 7-day one-time invitation link. Owner only."""
    _require_server_mode(request)
    created = service.create_invitation(person, name=body.name, role=body.role)
    # Behind a proxy the request can show another address, so the configured one is used.
    public_address = request.app.state.public_address
    base_url = public_address.url if public_address else str(request.base_url).rstrip("/")
    record = created.invitation
    return CreatedInvitationAnswer(
        id=record.id,
        name=record.name,
        role=Role(record.role),
        created_at=record.created_at,
        expires_at=record.expires_at,
        token=created.token,
        link=f"{base_url}/invite/{created.token}",
    )


@router.delete("/invitations/{invitation_id}", status_code=204)
def cancel_invitation(
    invitation_id: str,
    request: Request,
    person: CurrentPerson,
    service: Service,
) -> None:
    """Cancel an open invitation. Owner only."""
    _require_server_mode(request)
    service.cancel_invitation(person, invitation_id)


@router.get("/invitations/open/{token}")
def open_invitation(
    token: str,
    request: Request,
    service: Service,
) -> OpenInvitationAnswer:
    """Check an invitation link before accepting it."""
    _require_server_mode(request)
    record = service.open_invitation(token)
    return OpenInvitationAnswer(
        name=record.name, role=Role(record.role), expires_at=record.expires_at
    )


@router.post("/invitations/open/{token}", status_code=201)
def accept_invitation(
    token: str,
    body: AcceptInvitationInput,
    request: Request,
    response: Response,
    service: Service,
) -> SessionAnswer:
    """Accept an invitation, create the account and sign in."""
    accounts = _require_server_mode(request)
    result = service.accept_invitation(token, email=body.email, password=body.password)
    accounts.set_session_cookie(response, result.session_token)
    return SessionAnswer(
        mode=accounts.mode,
        person=PersonSummary.of(result.person),
        needs_setup=False,
    )

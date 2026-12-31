"""Web routes for session, setup, password changes, sessions and password resets."""

from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel, ConfigDict

from research_bridge_server.accounts.auth import SESSION_COOKIE, PasswordAccounts
from research_bridge_server.accounts.repository import SessionRecord
from research_bridge_server.accounts.service import AccountsService
from research_bridge_server.core.dependencies import CurrentPerson, CurrentTime, RequestTransaction
from research_bridge_server.core.exceptions import RefusedByRule, Unauthorized
from research_bridge_server.core.identity import Person
from research_bridge_server.core.schemas import STRICT, Name, Secret
from research_bridge_server.database.engine import transaction

router = APIRouter(prefix="/api", tags=["accounts"])


class PersonSummary(BaseModel):
    """Safe person details returned to the browser."""

    id: str
    name: str
    role: str

    @classmethod
    def of(cls, person: Person) -> "PersonSummary":
        """Build a summary from a Person."""
        return cls(id=person.id, name=person.name, role=person.role)


class SessionAnswer(BaseModel):
    """The current session state."""

    mode: str
    person: PersonSummary | None
    needs_setup: bool


class SetupInput(BaseModel):
    """First-time owner account setup."""

    model_config = STRICT

    name: Name
    email: Secret
    password: Secret
    setup_code: Secret


class SignInInput(BaseModel):
    """Email and password sign-in."""

    model_config = STRICT

    email: Secret
    password: Secret


class PasswordChangeInput(BaseModel):
    """Change the signed-in person's password."""

    model_config = ConfigDict(extra="forbid")

    old: Secret
    new: Secret


class PasswordResetInput(BaseModel):
    """Set a new password using a one-time reset token."""

    model_config = STRICT

    token: Secret
    password: Secret


class SessionItemAnswer(BaseModel):
    """One active session shown in the person's session list."""

    id: str
    created_at: datetime
    last_seen_at: datetime
    expires_at: datetime
    current: bool

    @classmethod
    def of(cls, record: SessionRecord, current_id: str | None) -> "SessionItemAnswer":
        """Build a session list item."""
        return cls(
            id=record.id,
            created_at=record.created_at,
            last_seen_at=record.last_seen_at,
            expires_at=record.expires_at,
            current=record.id == current_id,
        )


class RemovedSessionsAnswer(BaseModel):
    """How many other sessions were ended."""

    removed: int


def _accounts_service(transaction: RequestTransaction, now: CurrentTime) -> AccountsService:
    return AccountsService(transaction, now)


type Service = Annotated[AccountsService, Depends(_accounts_service)]


def _require_server_accounts(request: Request) -> PasswordAccounts:
    accounts = request.app.state.accounts
    if not isinstance(accounts, PasswordAccounts):
        raise RefusedByRule(
            "Sign-in is only used in server mode. Set APP_MODE=server and PUBLIC_URL to enable it."
        )
    return accounts


def _client_ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"


@router.get("/session")
def get_session(
    request: Request,
    transaction: RequestTransaction,
    service: Service,
) -> SessionAnswer:
    """Return the current mode, signed-in person (if any) and whether setup is needed."""
    accounts = request.app.state.accounts
    person = accounts.identify(request, transaction)
    needs_setup = service.needs_setup() if accounts.mode == "server" else False
    return SessionAnswer(
        mode=accounts.mode,
        person=PersonSummary.of(person) if person else None,
        needs_setup=needs_setup,
    )


@router.post("/setup", status_code=201)
def setup_owner(
    body: SetupInput,
    request: Request,
    response: Response,
    service: Service,
) -> SessionAnswer:
    """Create the first owner account with the setup code printed at startup."""
    accounts = _require_server_accounts(request)
    result = service.setup_owner(
        name=body.name,
        email=body.email,
        password=body.password,
        setup_code=body.setup_code,
    )
    accounts.set_session_cookie(response, result.session_token)
    return SessionAnswer(
        mode=accounts.mode,
        person=PersonSummary.of(result.person),
        needs_setup=False,
    )


@router.post("/session")
def sign_in(
    body: SignInInput,
    request: Request,
    response: Response,
    now: CurrentTime,
) -> SessionAnswer:
    """Sign in with email and password and receive a fresh session cookie."""
    accounts = _require_server_accounts(request)
    client_ip = _client_ip(request)
    old_token = request.cookies.get(SESSION_COOKIE)
    failure: Unauthorized | None = None
    # Failures must commit even though the route answers 401.
    with transaction(request.app.state.engine) as connection:
        service = AccountsService(connection, now)
        try:
            result = service.sign_in(
                email=body.email,
                password=body.password,
                client_ip=client_ip,
                old_token=old_token,
            )
        except Unauthorized as caught:
            failure = caught
    if failure is not None:
        raise failure
    accounts.set_session_cookie(response, result.session_token)
    return SessionAnswer(
        mode=accounts.mode,
        person=PersonSummary.of(result.person),
        needs_setup=False,
    )


@router.delete("/session", status_code=204)
def sign_out(
    request: Request,
    response: Response,
    service: Service,
) -> None:
    """End the current session and clear its cookie."""
    accounts = request.app.state.accounts
    if isinstance(accounts, PasswordAccounts):
        service.sign_out(request.cookies.get(SESSION_COOKIE))
        accounts.clear_session_cookie(response)


@router.post("/me/password", status_code=204)
def change_password(
    body: PasswordChangeInput,
    request: Request,
    person: CurrentPerson,
    now: CurrentTime,
) -> None:
    """Change the signed-in person's password and end all other sessions."""
    accounts = _require_server_accounts(request)
    failure: Unauthorized | None = None
    # A wrong password must be counted even though the route answers 401.
    with transaction(request.app.state.engine) as connection:
        try:
            AccountsService(connection, now).change_password(
                person_id=person.id,
                current_session_id=accounts.current_session_id(request, connection),
                client_ip=_client_ip(request),
                old_password=body.old,
                new_password=body.new,
            )
        except Unauthorized as caught:
            failure = caught
    if failure is not None:
        raise failure


@router.get("/me/sessions")
def list_sessions(
    request: Request,
    person: CurrentPerson,
    transaction: RequestTransaction,
    service: Service,
) -> list[SessionItemAnswer]:
    """List the signed-in person's active sessions."""
    accounts = _require_server_accounts(request)
    current_id = accounts.current_session_id(request, transaction)
    return [SessionItemAnswer.of(item, current_id) for item in service.list_sessions(person.id)]


@router.delete("/me/sessions")
def end_other_sessions(
    request: Request,
    person: CurrentPerson,
    transaction: RequestTransaction,
    service: Service,
) -> RemovedSessionsAnswer:
    """End every session for the signed-in person except the current one."""
    accounts = _require_server_accounts(request)
    current_id = accounts.current_session_id(request, transaction)
    removed = service.end_other_sessions(person.id, current_id)
    return RemovedSessionsAnswer(removed=removed)


@router.post("/password-reset", status_code=204)
def reset_password(
    body: PasswordResetInput,
    request: Request,
    service: Service,
) -> None:
    """Set a new password using a one-time reset link token."""
    _require_server_accounts(request)
    service.reset_password(token=body.token, new_password=body.password)

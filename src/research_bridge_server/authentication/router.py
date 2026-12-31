"""The web addresses for signing in, sessions and passwords."""

from collections.abc import Callable
from datetime import datetime

from fastapi import APIRouter, Request, Response

from research_bridge_server.authentication.dependencies import (
    SESSION_COOKIE,
    Authentication,
    CurrentSessionId,
    PasswordAccounts,
    ServerAccounts,
)
from research_bridge_server.authentication.models import SignInResult
from research_bridge_server.authentication.schemas import (
    ChangePasswordRequest,
    PersonSummaryResponse,
    RemovedSessionsResponse,
    ResetPasswordRequest,
    SessionItemResponse,
    SessionResponse,
    SetUpRequest,
    SignInRequest,
)
from research_bridge_server.authentication.service import AuthenticationService
from research_bridge_server.core.dependencies import CurrentPerson, CurrentTime, RequestTransaction
from research_bridge_server.core.exceptions import AuthenticationError
from research_bridge_server.database.engine import transaction

router = APIRouter(prefix="/api", tags=["accounts"])


@router.get("/session")
def get_session(
    request: Request,
    transaction: RequestTransaction,
    now: CurrentTime,
    service: Authentication,
) -> SessionResponse:
    """Return the current mode, signed-in person (if any) and whether setup is needed."""
    accounts = request.app.state.accounts
    person = accounts.identify(request, transaction, now)
    needs_setup = service.needs_setup() if accounts.mode == "server" else False
    return SessionResponse(
        mode=accounts.mode,
        person=PersonSummaryResponse.of(person) if person else None,
        needs_setup=needs_setup,
    )


@router.post("/setup", status_code=201)
def setup_owner(
    body: SetUpRequest, response: Response, accounts: ServerAccounts, service: Authentication
) -> SessionResponse:
    """Create the first owner account with the setup code printed at startup."""
    result = service.setup_owner(
        name=body.name, email=body.email, password=body.password, setup_code=body.setup_code
    )
    return _signed_in(result, response, accounts)


@router.post("/session")
def sign_in(
    body: SignInRequest,
    request: Request,
    response: Response,
    accounts: ServerAccounts,
    now: CurrentTime,
) -> SessionResponse:
    """Sign in with email and password and receive a fresh session cookie."""
    result = _count_a_refusal(
        request,
        now,
        lambda service: service.sign_in(
            email=body.email,
            password=body.password,
            client_ip=_client_ip(request),
            old_token=request.cookies.get(SESSION_COOKIE),
        ),
    )
    return _signed_in(result, response, accounts)


@router.delete("/session", status_code=204)
def sign_out(
    request: Request,
    response: Response,
    service: Authentication,
) -> None:
    """End the current session and clear its cookie."""
    accounts = request.app.state.accounts
    if isinstance(accounts, PasswordAccounts):
        service.sign_out(request.cookies.get(SESSION_COOKIE))
        accounts.clear_session_cookie(response)


@router.post("/me/password", status_code=204)
def change_password(
    body: ChangePasswordRequest,
    request: Request,
    session_id: CurrentSessionId,
    person: CurrentPerson,
    now: CurrentTime,
) -> None:
    """Change the signed-in person's password and end all other sessions."""
    _count_a_refusal(
        request,
        now,
        lambda service: service.change_password(
            person_id=person.id,
            current_session_id=session_id,
            client_ip=_client_ip(request),
            old_password=body.old,
            new_password=body.new,
        ),
    )


@router.get("/me/sessions")
def list_sessions(
    session_id: CurrentSessionId, person: CurrentPerson, service: Authentication
) -> list[SessionItemResponse]:
    """List the signed-in person's active sessions."""
    return [SessionItemResponse.of(item, session_id) for item in service.list_sessions(person.id)]


@router.delete("/me/sessions")
def end_other_sessions(
    session_id: CurrentSessionId, person: CurrentPerson, service: Authentication
) -> RemovedSessionsResponse:
    """End every session for the signed-in person except the current one."""
    return RemovedSessionsResponse(removed=service.end_other_sessions(person.id, session_id))


@router.post("/password-reset", status_code=204)
def reset_password(
    body: ResetPasswordRequest, _accounts: ServerAccounts, service: Authentication
) -> None:
    """Set a new password using a one-time reset link token."""
    service.reset_password(token=body.token, new_password=body.password)


def _count_a_refusal[ResultT](
    request: Request, now: datetime, action: Callable[[AuthenticationService], ResultT]
) -> ResultT:
    """Run in an own transaction that is saved also when the password was wrong.

    Otherwise the refusal would undo the record of the failed guess, and guesses had no limit.
    """
    refusal: AuthenticationError | None = None
    with transaction(request.app.state.engine) as connection:
        try:
            result = action(AuthenticationService(connection, now))
        except AuthenticationError as error:
            refusal = error
    if refusal is not None:
        raise refusal
    return result


def _signed_in(
    result: SignInResult, response: Response, accounts: PasswordAccounts
) -> SessionResponse:
    accounts.set_session_cookie(response, result.session_token)
    return SessionResponse(
        mode=accounts.mode, person=PersonSummaryResponse.of(result.person), needs_setup=False
    )


def _client_ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"

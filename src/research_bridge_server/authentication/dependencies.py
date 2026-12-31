"""How a request proves who sends it, and the services behind that."""

from datetime import datetime, timedelta
from typing import Annotated

from fastapi import Depends, Request, Response
from sqlalchemy import Connection

from research_bridge_server.authentication.account_repository import AccountRepository
from research_bridge_server.authentication.models import SESSION_MAX_AGE
from research_bridge_server.authentication.service import AuthenticationService
from research_bridge_server.authentication.session_repository import SessionRepository
from research_bridge_server.core.dependencies import CurrentTime, RequestTransaction
from research_bridge_server.core.exceptions import RefusedByRule
from research_bridge_server.core.identity import LOCAL_PERSON, Person
from research_bridge_server.core.tokens import hash_token

SESSION_COOKIE = "rb_session"
_SEEN_EVERY = timedelta(minutes=1)
"""Often enough for a limit of days, without a write for every request."""


class LocalAccounts:
    """Personal mode: always returns the single local person without sign-in."""

    mode = "personal"

    def __init__(self, person: Person = LOCAL_PERSON) -> None:
        self.person = person

    def identify(
        self, request: Request, connection: Connection | None, now: datetime
    ) -> Person | None:
        """Always return the local person."""
        del request, connection, now
        return self.person


class PasswordAccounts:
    """Server mode: identifies a person from the session cookie stored in PostgreSQL."""

    mode = "server"

    def __init__(self, *, cookie_secure: bool) -> None:
        self.cookie_secure = cookie_secure

    def identify(
        self, request: Request, connection: Connection | None, now: datetime
    ) -> Person | None:
        """Return the signed-in person if the session cookie is active."""
        if connection is None:
            return None
        token = request.cookies.get(SESSION_COOKIE)
        if not token:
            return None
        sessions = SessionRepository(connection)
        found = sessions.find_session_by_token_hash(hash_token(token))
        if found is None:
            return None
        session, person = found
        if session.is_expired(now):
            sessions.delete_session_by_token_hash(hash_token(token))
            return None
        if now - session.last_seen_at >= _SEEN_EVERY:
            sessions.touch_session(session.id, now)
            AccountRepository(connection).touch_person(person.id, now)
        return person

    def current_session_id(self, request: Request, connection: Connection) -> str | None:
        """Return the active session ID for the cookie on this request."""
        token = request.cookies.get(SESSION_COOKIE)
        if not token:
            return None
        found = SessionRepository(connection).find_session_by_token_hash(hash_token(token))
        return found[0].id if found else None

    def set_session_cookie(self, response: Response, token: str) -> None:
        """Attach the session cookie with HttpOnly, SameSite=Lax and optional Secure."""
        response.set_cookie(
            key=SESSION_COOKIE,
            value=token,
            max_age=int(SESSION_MAX_AGE.total_seconds()),
            httponly=True,
            secure=self.cookie_secure,
            samesite="lax",
            path="/",
        )

    def clear_session_cookie(self, response: Response) -> None:
        """Remove the session cookie from the browser."""
        response.delete_cookie(
            key=SESSION_COOKIE,
            httponly=True,
            secure=self.cookie_secure,
            samesite="lax",
            path="/",
        )


def authentication_service(
    transaction: RequestTransaction, now: CurrentTime
) -> AuthenticationService:
    """Give a route the service for this request."""
    return AuthenticationService(transaction, now)


def password_accounts(request: Request) -> PasswordAccounts:
    """Return the password sign-in. Raises RefusedByRule in personal mode."""
    accounts = request.app.state.accounts
    if not isinstance(accounts, PasswordAccounts):
        raise RefusedByRule(
            "Sign-in, people and invitations are only used in server mode. Set APP_MODE=server "
            "and PUBLIC_URL to enable them."
        )
    return accounts


type Authentication = Annotated[AuthenticationService, Depends(authentication_service)]
type ServerAccounts = Annotated[PasswordAccounts, Depends(password_accounts)]


def current_session_id(
    request: Request, accounts: ServerAccounts, transaction: RequestTransaction
) -> str | None:
    """Return which session this browser uses."""
    return accounts.current_session_id(request, transaction)


type CurrentSessionId = Annotated[str | None, Depends(current_session_id)]

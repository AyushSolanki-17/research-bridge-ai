"""The small Accounts interface and its personal and password implementations."""

from datetime import UTC, datetime, timedelta
from typing import Protocol

from fastapi import Request, Response
from sqlalchemy import Connection

from research_bridge_server.accounts.passwords import hash_token
from research_bridge_server.accounts.repository import AccountsRepository
from research_bridge_server.core.identity import LOCAL_PERSON, Person

SESSION_COOKIE = "rb_session"
SESSION_MAX_AGE = timedelta(days=30)
SESSION_IDLE_TIMEOUT = timedelta(days=7)


class Accounts(Protocol):
    """Answers one question: which person makes this request."""

    mode: str

    def identify(self, request: Request, connection: Connection | None) -> Person | None:
        """Return the person for this request, or None when anonymous."""
        ...


class LocalAccounts:
    """Personal mode: always returns the single local person without sign-in."""

    mode = "personal"

    def identify(self, request: Request, connection: Connection | None) -> Person | None:
        """Always return the local person."""
        del request, connection
        return LOCAL_PERSON


class PasswordAccounts:
    """Server mode: identifies a person from the session cookie stored in PostgreSQL."""

    mode = "server"

    def __init__(self, *, cookie_secure: bool) -> None:
        self.cookie_secure = cookie_secure

    def identify(self, request: Request, connection: Connection | None) -> Person | None:
        """Return the signed-in person if the session cookie is active."""
        if connection is None:
            return None
        token = request.cookies.get(SESSION_COOKIE)
        if not token:
            return None
        now = _current_time_for_request(request)
        store = AccountsRepository(connection)
        found = store.find_session_by_token_hash(hash_token(token))
        if found is None:
            return None
        session, account = found
        if is_expired(session.expires_at, session.last_seen_at, now):
            store.delete_session_by_token_hash(hash_token(token))
            return None
        if now - session.last_seen_at >= timedelta(seconds=1):
            store.touch_session(session.id, now)
            store.touch_person(account.id, now)
        return Person(
            id=account.id,
            organization_id=account.organization_id,
            name=account.name,
            role=account.role,
        )

    def current_session_id(self, request: Request, connection: Connection) -> str | None:
        """Return the active session ID for the cookie on this request."""
        token = request.cookies.get(SESSION_COOKIE)
        if not token:
            return None
        found = AccountsRepository(connection).find_session_by_token_hash(hash_token(token))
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


def is_expired(expires_at: datetime, last_seen_at: datetime, now: datetime) -> bool:
    """Whether a session is too old, or has not been used for too long."""
    return now >= expires_at or now >= last_seen_at + SESSION_IDLE_TIMEOUT


def _current_time_for_request(request: Request) -> datetime:
    from research_bridge_server.core.dependencies import current_time

    override = request.app.dependency_overrides.get(current_time)
    if override is not None:
        result: datetime = override()
        return result
    return datetime.now(UTC)

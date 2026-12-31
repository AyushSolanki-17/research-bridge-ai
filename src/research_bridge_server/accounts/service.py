"""Authentication rules: setup, sign-in, limits, sessions, passwords and resets."""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy import Connection

from research_bridge_server.accounts.auth import SESSION_MAX_AGE, is_expired
from research_bridge_server.accounts.passwords import (
    check_password_length,
    hash_password,
    hash_token,
    new_setup_code,
    new_token,
    tokens_match,
    verify_dummy_password,
    verify_password,
)
from research_bridge_server.accounts.repository import (
    AccountRecord,
    AccountsRepository,
    SessionRecord,
)
from research_bridge_server.core.exceptions import (
    Forbidden,
    InputInvalid,
    NotFound,
    RefusedByRule,
    TooManyAttempts,
    Unauthorized,
)
from research_bridge_server.core.identity import LOCAL_PERSON, Person

LOGIN_MAX_FAILURES = 7
LOGIN_WINDOW = timedelta(minutes=15)
RESET_LIFETIME = timedelta(minutes=30)
MAX_EMAIL_LENGTH = 254

_WRONG_CREDENTIALS = "That email or password is not right."


@dataclass(frozen=True, slots=True)
class SignInResult:
    """The signed-in person and the raw session token to place in a cookie."""

    person: Person
    session_token: str


def normalize_email(email: str) -> str:
    """Trim and lowercase an email address."""
    cleaned = email.strip().lower()
    if not cleaned or "@" not in cleaned or len(cleaned) > MAX_EMAIL_LENGTH:
        raise InputInvalid("Enter a valid email address.")
    return cleaned


def ensure_setup_code(connection: Connection) -> str | None:
    """Create and return a one-time setup code if no account exists yet."""
    store = AccountsRepository(connection)
    if store.count_people() > 0:
        return None
    code = new_setup_code()
    store.save_setup_code_hash(hash_token(code))
    return code


class AccountsService:
    """Business logic for sign-in, setup, passwords and sessions."""

    def __init__(self, connection: Connection, now: datetime) -> None:
        self._store = AccountsRepository(connection)
        self._now = now

    def needs_setup(self) -> bool:
        """Return whether the server still needs its first owner account."""
        return self._store.count_people() == 0

    def setup_owner(
        self,
        *,
        name: str,
        email: str,
        password: str,
        setup_code: str,
    ) -> SignInResult:
        """Create the first owner account using the one-time terminal setup code."""
        self._store.lock_accounts()
        if self._store.count_people() > 0:
            raise RefusedByRule("Setup has already been completed.")
        state = self._store.get_setup_state()
        if state is None or state.used_at is not None:
            raise RefusedByRule("Setup has already been completed.")
        if not tokens_match(setup_code.strip(), state.code_hash):
            raise Forbidden("That setup code is not valid.")
        normalized_email = normalize_email(email)
        check_password_length(password)
        account = self._store.create_person(
            # What was made in personal mode stays with the first owner.
            organization_id=LOCAL_PERSON.organization_id,
            name=name.strip(),
            email=normalized_email,
            password_hash=hash_password(password),
            role="owner",
            now=self._now,
        )
        self._store.mark_setup_used(self._now)
        token = self._issue_session(account.id)
        return SignInResult(person=_to_person(account), session_token=token)

    def sign_in(
        self,
        *,
        email: str,
        password: str,
        client_ip: str,
        old_token: str | None = None,
    ) -> SignInResult:
        """Check email and password with rate limits and issue a fresh session."""
        normalized_email = email.strip().lower()
        email_key = hash_token(normalized_email)
        self._refuse_after_too_many_guesses(client_ip, email_key)
        account = self._store.find_person_by_email(normalized_email)
        if account is None:
            verify_dummy_password(password)
            self._store.record_failure(client_ip, email_key, self._now)
            raise Unauthorized(_WRONG_CREDENTIALS)
        if not verify_password(account.password_hash, password):
            self._store.record_failure(client_ip, email_key, self._now)
            raise Unauthorized(_WRONG_CREDENTIALS)
        if old_token:
            self._store.delete_session_by_token_hash(hash_token(old_token))
        token = self._issue_session(account.id)
        self._store.touch_person(account.id, self._now)
        return SignInResult(person=_to_person(account), session_token=token)

    def sign_out(self, token: str | None) -> None:
        """End the session matching the given cookie token."""
        if token:
            self._store.delete_session_by_token_hash(hash_token(token))

    def change_password(
        self,
        *,
        person_id: str,
        current_session_id: str | None,
        client_ip: str,
        old_password: str,
        new_password: str,
    ) -> None:
        """Verify the old password, save the new one, and end all other sessions.

        A wrong old password counts as a failed sign-in, so save the transaction when this
        raises Unauthorized.
        """
        account = self._store.find_person_by_id(person_id)
        if account is None:
            raise Unauthorized("Sign in to continue.")
        email_key = hash_token(account.email)
        self._refuse_after_too_many_guesses(client_ip, email_key)
        if not verify_password(account.password_hash, old_password):
            self._store.record_failure(client_ip, email_key, self._now)
            raise Unauthorized("That current password is not right.")
        check_password_length(new_password)
        self._store.update_password_hash(account.id, hash_password(new_password))
        self._store.end_password_resets(account.id, self._now)
        if current_session_id:
            self._store.delete_other_sessions(account.id, current_session_id)
        else:
            self._store.delete_all_sessions(account.id)

    def list_sessions(self, person_id: str) -> Sequence[SessionRecord]:
        """Return the sessions of a person that still work."""
        return [
            session
            for session in self._store.list_sessions(person_id)
            if not is_expired(session.expires_at, session.last_seen_at, self._now)
        ]

    def end_other_sessions(self, person_id: str, current_session_id: str | None) -> int:
        """End all sessions for a person except the current one."""
        if current_session_id:
            return self._store.delete_other_sessions(person_id, current_session_id)
        return self._store.delete_all_sessions(person_id)

    def create_password_reset(self, email: str) -> str:
        """Create a one-time 30-minute reset token for the account with this email."""
        normalized_email = normalize_email(email)
        account = self._store.find_person_by_email(normalized_email)
        if account is None:
            raise NotFound("No account uses that email address.")
        token = new_token()
        self._store.create_password_reset(
            person_id=account.id,
            token_hash=hash_token(token),
            now=self._now,
            expires_at=self._now + RESET_LIFETIME,
        )
        return token

    def reset_password(self, *, token: str, new_password: str) -> None:
        """Set a new password using a valid one-time reset token and end all sessions."""
        check_password_length(new_password)
        self._store.lock_accounts()
        reset = self._store.find_password_reset(hash_token(token))
        if reset is None or reset.used_at is not None or self._now >= reset.expires_at:
            raise RefusedByRule("That password reset link is invalid or has expired.")
        self._store.update_password_hash(reset.person_id, hash_password(new_password))
        self._store.end_password_resets(reset.person_id, self._now)
        self._store.delete_all_sessions(reset.person_id)

    def _refuse_after_too_many_guesses(self, client_ip: str, email_key: str) -> None:
        # Otherwise guesses sent together would all be counted before any of them failed.
        self._store.lock_accounts()
        since = self._now - LOGIN_WINDOW
        failures = self._store.count_recent_failures(client_ip, email_key, since)
        if max(failures) >= LOGIN_MAX_FAILURES:
            raise TooManyAttempts("Too many wrong passwords. Wait 15 minutes and try again.")

    def _issue_session(self, person_id: str) -> str:
        token = new_token()
        self._store.create_session(
            person_id=person_id,
            token_hash=hash_token(token),
            now=self._now,
            expires_at=self._now + SESSION_MAX_AGE,
        )
        return token


def _to_person(account: AccountRecord) -> Person:
    return Person(
        id=account.id,
        organization_id=account.organization_id,
        name=account.name,
        role=account.role,
    )

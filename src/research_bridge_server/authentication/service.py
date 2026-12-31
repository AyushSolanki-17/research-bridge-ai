"""Authentication rules: setup, sign-in, limits, sessions, passwords and resets."""

import logging
from collections.abc import Sequence
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta

from sqlalchemy import Connection

from research_bridge_server.authentication.account_repository import AccountRepository
from research_bridge_server.authentication.credential_repository import CredentialRepository
from research_bridge_server.authentication.guess_limit import GuessLimit
from research_bridge_server.authentication.models import (
    SESSION_MAX_AGE,
    AccountRecord,
    SessionRecord,
    SignInResult,
    normalize_email,
)
from research_bridge_server.authentication.passwords import (
    check_password_length,
    hash_password,
    new_setup_code,
    verify_dummy_password,
    verify_password,
)
from research_bridge_server.authentication.session_repository import SessionRepository
from research_bridge_server.core.exceptions import (
    AuthenticationError,
    ConflictError,
    NotFoundError,
    PermissionDeniedError,
)
from research_bridge_server.core.identity import LOCAL_PERSON
from research_bridge_server.core.tokens import hash_token, new_token, tokens_match
from research_bridge_server.database.locks import lock_accounts
from research_bridge_server.people.events import AccessReduced

logger = logging.getLogger(__name__)

RESET_LIFETIME = timedelta(minutes=30)

_WRONG_CREDENTIALS = "That email or password is not right."


@dataclass(frozen=True, slots=True)
class NewAccount:
    """What a new account starts with. The password never appears in a log."""

    organization_id: str
    name: str
    email: str
    password: str = field(repr=False)
    role: str


def ensure_setup_code(connection: Connection) -> str | None:
    """Create and return a one-time setup code if no account exists yet."""
    if AccountRepository(connection).count_people() > 0:
        return None
    code = new_setup_code()
    CredentialRepository(connection).save_setup_code_hash(hash_token(code))
    return code


def end_sessions_of(connection: Connection, event: AccessReduced) -> None:
    """Listener: a removed person is signed out everywhere at once."""
    if event.is_removed:
        SessionRepository(connection).delete_all_sessions(event.person_id)


class AuthenticationService:
    """Business logic for sign-in, setup, passwords and sessions."""

    def __init__(self, connection: Connection, now: datetime) -> None:
        self._connection = connection
        self._accounts = AccountRepository(connection)
        self._sessions = SessionRepository(connection)
        self._credentials = CredentialRepository(connection)
        self._guesses = GuessLimit(connection, now)
        self._now = now

    def needs_setup(self) -> bool:
        """Return whether the server still needs its first owner account."""
        return self._accounts.count_people() == 0

    def setup_owner(
        self,
        *,
        name: str,
        email: str,
        password: str,
        setup_code: str,
    ) -> SignInResult:
        """Create the first owner account using the one-time terminal setup code."""
        lock_accounts(self._connection)
        if self._accounts.count_people() > 0:
            raise ConflictError("Setup has already been completed.")
        state = self._credentials.get_setup_state()
        if state is None or state.used_at is not None:
            raise ConflictError("Setup has already been completed.")
        if not tokens_match(setup_code.strip(), state.code_hash):
            raise PermissionDeniedError("That setup code is not valid.")
        self._credentials.mark_setup_used(self._now)
        # What was made in personal mode stays with the first owner.
        return self.open_account(
            NewAccount(LOCAL_PERSON.organization_id, name.strip(), email, password, "owner")
        )

    def open_account(self, new: NewAccount) -> SignInResult:
        """Create an account and sign in. A removed person gets their old account back.

        Call `lock_accounts` first. Raises InvalidInputError or ConflictError.
        """
        email = normalize_email(new.email)
        removed = self._accounts.find_removed_person(new.organization_id, email)
        if removed is None and self._accounts.email_exists(email):
            raise ConflictError("An account already uses that email address.")
        check_password_length(new.password)
        password_hash = hash_password(new.password)
        if removed is None:
            account = self._accounts.create_person(
                organization_id=new.organization_id,
                name=new.name,
                email=email,
                password_hash=password_hash,
                role=new.role,
                now=self._now,
            )
        else:
            account = self._bring_back(removed, new, password_hash)
        logger.info("account opened", extra={"person_id": account.id, "role": account.role})
        return SignInResult(account.to_person(), self._issue_session(account.id))

    def _bring_back(
        self, removed: AccountRecord, new: NewAccount, password_hash: str
    ) -> AccountRecord:
        """Use the same record again, so the history of their work stays theirs."""
        self._accounts.restore_person(
            removed.id, name=new.name, password_hash=password_hash, role=new.role, now=self._now
        )
        # A reset link from before the removal must not open the account again.
        self._credentials.end_password_resets(removed.id, self._now)
        return replace(removed, name=new.name, role=new.role)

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
        self._guesses.refuse_too_many(client_ip, email_key)
        account = self._accounts.find_person_by_email(normalized_email)
        if account is None:
            verify_dummy_password(password)
        elif verify_password(account.password_hash, password):
            account = self._lock_unchanged(account)
        else:
            account = None
        if account is None:
            self._guesses.record_failure(client_ip, email_key)
            raise AuthenticationError(_WRONG_CREDENTIALS)
        if old_token:
            self._sessions.delete_session_by_token_hash(hash_token(old_token))
        token = self._issue_session(account.id)
        self._accounts.touch_person(account.id, self._now)
        logger.info("signed in", extra={"person_id": account.id})
        return SignInResult(person=account.to_person(), session_token=token)

    def sign_out(self, token: str | None) -> None:
        """End the session matching the given cookie token."""
        if token:
            self._sessions.delete_session_by_token_hash(hash_token(token))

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
        raises AuthenticationError.
        """
        account = self._accounts.find_person_by_id(person_id)
        if account is None:
            raise AuthenticationError("Sign in to continue.")
        email_key = hash_token(account.email)
        self._guesses.refuse_too_many(client_ip, email_key)
        is_right = verify_password(account.password_hash, old_password)
        if not is_right or self._lock_unchanged(account) is None:
            self._guesses.record_failure(client_ip, email_key)
            raise AuthenticationError("That current password is not right.")
        check_password_length(new_password)
        self._accounts.update_password_hash(account.id, hash_password(new_password))
        self._credentials.end_password_resets(account.id, self._now)
        if current_session_id:
            self._sessions.delete_other_sessions(account.id, current_session_id)
        else:
            self._sessions.delete_all_sessions(account.id)
        logger.info("password changed", extra={"person_id": account.id})

    def list_sessions(self, person_id: str) -> Sequence[SessionRecord]:
        """Return the sessions of a person that still work."""
        return [
            session
            for session in self._sessions.list_sessions(person_id)
            if not session.is_expired(self._now)
        ]

    def end_other_sessions(self, person_id: str, current_session_id: str | None) -> int:
        """End all sessions for a person except the current one."""
        if current_session_id:
            return self._sessions.delete_other_sessions(person_id, current_session_id)
        return self._sessions.delete_all_sessions(person_id)

    def create_password_reset(self, email: str) -> str:
        """Create a one-time 30-minute reset token for the account with this email."""
        normalized_email = normalize_email(email)
        account = self._accounts.find_person_by_email(normalized_email)
        if account is None:
            raise NotFoundError("No account uses that email address.")
        token = new_token()
        self._credentials.create_password_reset(
            person_id=account.id,
            token_hash=hash_token(token),
            now=self._now,
            expires_at=self._now + RESET_LIFETIME,
        )
        logger.info("password reset link created", extra={"person_id": account.id})
        return token

    def reset_password(self, *, token: str, new_password: str) -> None:
        """Set a new password using a valid one-time reset token and end all sessions."""
        check_password_length(new_password)
        lock_accounts(self._connection)
        reset = self._credentials.find_password_reset(hash_token(token))
        if reset is not None and self._accounts.lock_person(reset.person_id):
            # A new password, saved while we waited for the person, ends this link.
            reset = self._credentials.find_password_reset(hash_token(token))
        if reset is None or reset.used_at is not None or self._now >= reset.expires_at:
            raise ConflictError("That password reset link is invalid or has expired.")
        self._accounts.update_password_hash(reset.person_id, hash_password(new_password))
        self._credentials.end_password_resets(reset.person_id, self._now)
        self._sessions.delete_all_sessions(reset.person_id)
        logger.info("password reset", extra={"person_id": reset.person_id})

    def _lock_unchanged(self, account: AccountRecord) -> AccountRecord | None:
        """Lock the person whose password was right, or return None if it is no longer valid.

        Checking a password takes a while. A reset or a removal in that time must win.
        """
        locked = self._accounts.lock_person(account.id)
        is_same = locked is not None and locked.password_hash == account.password_hash
        return locked if is_same else None

    def _issue_session(self, person_id: str) -> str:
        token = new_token()
        self._sessions.create_session(
            person_id=person_id,
            token_hash=hash_token(token),
            now=self._now,
            expires_at=self._now + SESSION_MAX_AGE,
        )
        return token

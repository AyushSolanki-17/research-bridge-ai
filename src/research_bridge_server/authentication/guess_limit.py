"""Stops somebody from guessing passwords, by address and by account."""

import logging
from datetime import datetime, timedelta

from sqlalchemy import Connection

from research_bridge_server.authentication.credential_repository import CredentialRepository
from research_bridge_server.core.exceptions import RateLimitError
from research_bridge_server.database.locks import lock_words

logger = logging.getLogger(__name__)

LOGIN_MAX_FAILURES = 7
LOGIN_WINDOW = timedelta(minutes=15)


class GuessLimit:
    """Counts failed sign-ins inside one transaction."""

    def __init__(self, connection: Connection, now: datetime) -> None:
        self._connection = connection
        self._credentials = CredentialRepository(connection)
        self._now = now

    def refuse_too_many(self, client_ip: str, email_key: str) -> None:
        """Raise RateLimitError after too many failures from this address or for this account."""
        # Otherwise guesses sent together would all be counted before any of them failed.
        lock_words(self._connection, client_ip, email_key)
        failures = self._credentials.count_recent_failures(
            client_ip, email_key, self._now - LOGIN_WINDOW
        )
        if max(failures) >= LOGIN_MAX_FAILURES:
            raise RateLimitError("Too many wrong passwords. Wait a while, then try again.")

    def record_failure(self, client_ip: str, email_key: str) -> None:
        """Remember a failed sign-in, and forget those that no longer count."""
        self._credentials.record_failure(client_ip, email_key, self._now)
        self._credentials.forget_failures_before(self._now - LOGIN_WINDOW)
        logger.warning("wrong password", extra={"client_ip": client_ip})

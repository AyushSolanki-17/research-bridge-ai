"""Locks for rules that first read and then write."""

from sqlalchemy import Connection, func, select

_ACCOUNTS_LOCK = 0x52420001
"""Names our PostgreSQL advisory lock. Any number that nothing else in the database uses."""


def lock_accounts(connection: Connection) -> None:
    """Wait until no other request is changing accounts, until this transaction ends.

    A rule that first counts or reads and then writes must not run twice at the same time.
    """
    connection.execute(select(func.pg_advisory_xact_lock(_ACCOUNTS_LOCK)))

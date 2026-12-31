"""Locks for rules that first read and then write."""

from sqlalchemy import Connection, func, select

_ACCOUNTS_LOCK = 0x52420001
"""Names our PostgreSQL advisory lock. Any number that nothing else in the database uses."""

_FIRST_WORD, _SECOND_WORD = 0x5242, 0x5243


def lock_accounts(connection: Connection) -> None:
    """Wait until no other request is changing accounts, until this transaction ends.

    A rule that first counts or reads and then writes must not run twice at the same time.
    """
    connection.execute(select(func.pg_advisory_xact_lock(_ACCOUNTS_LOCK)))


def lock_words(connection: Connection, first: str, second: str) -> None:
    """Wait until no other request holds either of these two words, until this transaction ends.

    Always pass the same kind of word first. Two requests then never wait for each other.
    """
    connection.execute(select(func.pg_advisory_xact_lock(_FIRST_WORD, func.hashtext(first))))
    connection.execute(select(func.pg_advisory_xact_lock(_SECOND_WORD, func.hashtext(second))))

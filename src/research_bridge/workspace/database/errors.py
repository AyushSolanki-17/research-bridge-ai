"""What can go wrong with the database. Every message is safe to show and to log."""

import psycopg
from sqlalchemy.exc import DBAPIError


class DatabaseError(Exception):
    """The database cannot be used as asked."""


class DatabaseAddressInvalid(DatabaseError):
    """The address of the database is missing or is not one for PostgreSQL."""


class DatabaseUnavailable(DatabaseError):
    """PostgreSQL did not accept the connection."""


class DatabaseUpgradeFailed(DatabaseError):
    """The upgrade stopped, and the tables are as they were before it."""


class DatabaseInUse(DatabaseError):
    """A server and a restore cannot use one database at the same time."""


class BackupFailed(DatabaseError):
    """No backup was written."""


class RestoreFailed(DatabaseError):
    """The backup was not restored, and the database is as it was before."""


def short_reason(error: DBAPIError) -> str:
    """PostgreSQL's own short reason, without the details, which can hold a person's data."""
    original = error.orig
    if isinstance(original, psycopg.Error) and original.diag.message_primary:
        return original.diag.message_primary
    return str(original).strip().removesuffix(".")

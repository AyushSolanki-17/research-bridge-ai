"""Reads the address of the database."""

from sqlalchemy import URL, make_url
from sqlalchemy.exc import ArgumentError

from research_bridge_server.database.exceptions import DatabaseAddressInvalid

_EXAMPLE = "postgresql://user:password@localhost:5433/research_bridge"


def parse_address(text: str) -> URL:
    """Turn `DATABASE_URL` into an address that uses our driver.

    Raises DatabaseAddressInvalid. Its message never repeats the text, which holds a password.
    """
    try:
        address = make_url(text)
    except (ArgumentError, ValueError):
        # Not chained, because the original error can contain the password.
        raise DatabaseAddressInvalid(
            f"DATABASE_URL is missing or cannot be read. Set it like {_EXAMPLE}."
        ) from None

    if address.get_backend_name() not in {"postgresql", "postgres"}:
        raise DatabaseAddressInvalid(
            f"DATABASE_URL must be for PostgreSQL, not {address.get_backend_name()}. "
            f"Set it like {_EXAMPLE}."
        )
    if not address.database:
        raise DatabaseAddressInvalid(
            f"DATABASE_URL does not name a database. Set it like {_EXAMPLE}."
        )
    return address.set(drivername="postgresql+psycopg")

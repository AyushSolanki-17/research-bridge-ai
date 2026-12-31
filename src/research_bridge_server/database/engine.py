"""How the server uses the database: one transaction for each piece of work."""

from collections.abc import Iterator
from contextlib import contextmanager

from sqlalchemy import URL, Connection, Engine, create_engine
from sqlalchemy.exc import OperationalError
from sqlalchemy.exc import TimeoutError as NoFreeConnection

from research_bridge_server.database.exceptions import DatabaseUnavailable, short_reason

_CONNECT_TIMEOUT_SECONDS = 5
_WAIT_FOR_FREE_CONNECTION_SECONDS = 10


def open_engine(address: URL) -> Engine:
    """Prepare the connections. Nothing is opened before the first use."""
    return create_engine(
        address,
        # A restarted database must not break the next request.
        pool_pre_ping=True,
        pool_timeout=_WAIT_FOR_FREE_CONNECTION_SECONDS,
        # Errors would otherwise repeat the person's text.
        hide_parameters=True,
        connect_args={"connect_timeout": _CONNECT_TIMEOUT_SECONDS},
    )


@contextmanager
def transaction(engine: Engine) -> Iterator[Connection]:
    """Unit of work: everything done with the connection is saved, or nothing after an error.

    Raises DatabaseUnavailable if there is no connection.
    """
    try:
        connection = engine.connect()
    except OperationalError as error:
        raise DatabaseUnavailable(
            f"The database {engine.url.database} at {engine.url.host}:{engine.url.port or 5432} "
            f"does not answer: {short_reason(error)}. Run `make db`, then try again."
        ) from error
    except NoFreeConnection as error:
        raise DatabaseUnavailable(
            "Every database connection is in use. Try again in a moment."
        ) from error
    with connection, connection.begin():
        yield connection

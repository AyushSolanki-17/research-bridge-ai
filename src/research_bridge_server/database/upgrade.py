"""Creates the database if it is missing and brings its tables up to date."""

import logging
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from alembic import command
from alembic.config import Config
from alembic.util import CommandError
from sqlalchemy import URL, Connection, NullPool, create_engine, text
from sqlalchemy.exc import DBAPIError, OperationalError

from research_bridge_server.database.exceptions import (
    DatabaseUnavailable,
    DatabaseUpgradeFailed,
    short_reason,
)

logger = logging.getLogger(__name__)

MIGRATIONS = Path(__file__).parent / "migrations"

_MAINTENANCE_DATABASE = "postgres"
"""Every PostgreSQL server has it. We connect to it to create ours."""

_CONNECT_TIMEOUT_SECONDS = 10


def upgrade_database(address: URL, migrations: Path = MIGRATIONS) -> None:
    """Create the database if it is missing, then run every migration it has not had yet.

    It is safe to repeat, and safe to start twice at once: the second waits for the first.
    All migrations of one upgrade are kept, or none. Raises DatabaseUnavailable or
    DatabaseUpgradeFailed.
    """
    with _connect(address.set(database=_MAINTENANCE_DATABASE)) as server:
        # CREATE DATABASE is not allowed inside a transaction.
        server.execution_options(isolation_level="AUTOCOMMIT")
        # PostgreSQL releases this lock when the connection closes, also after a crash.
        server.execute(text("SELECT pg_advisory_lock(hashtext(:name))"), {"name": address.database})
        _create_if_missing(server, address)
        _run_migrations(address, migrations)
    logger.info("database %s is ready", address.database)


def _create_if_missing(server: Connection, address: URL) -> None:
    exists = server.scalar(
        text("SELECT true FROM pg_database WHERE datname = :name"), {"name": address.database}
    )
    if exists:
        return

    quoted_name = server.dialect.identifier_preparer.quote_identifier(str(address.database))
    try:
        server.exec_driver_sql(f"CREATE DATABASE {quoted_name}")
    except DBAPIError as error:
        raise DatabaseUpgradeFailed(
            f"Database {address.database} does not exist and could not be created: "
            f"{short_reason(error)}. Create it, or use a user that may."
        ) from error
    logger.info("database %s created", address.database)


def _run_migrations(address: URL, migrations: Path) -> None:
    config = Config()
    config.set_main_option("script_location", str(migrations).replace("%", "%%"))
    with _connect(address) as connection:
        config.attributes["connection"] = connection
        try:
            command.upgrade(config, "head")
        except DBAPIError as error:
            raise DatabaseUpgradeFailed(
                f"Database {address.database} was not changed, because a migration failed: "
                f"{short_reason(error)}. The last 'Running upgrade' line names the migration. "
                "Fix it and run this again."
            ) from error
        except CommandError as error:
            raise DatabaseUpgradeFailed(
                f"Database {address.database} was not changed: {error}. "
                "See 'Database' in docs/debugging.md."
            ) from error


@contextmanager
def _connect(address: URL) -> Iterator[Connection]:
    """Open one connection and close it at the end. Raises DatabaseUnavailable."""
    engine = create_engine(
        address,
        poolclass=NullPool,
        hide_parameters=True,
        connect_args={"connect_timeout": _CONNECT_TIMEOUT_SECONDS},
    )
    try:
        connection = engine.connect()
    except OperationalError as error:
        raise DatabaseUnavailable(
            f"Cannot connect to database {address.database} at {address.host}:"
            f"{address.port or 5432}: {short_reason(error)}. "
            "Check that PostgreSQL runs and that DATABASE_URL is right."
        ) from error
    with connection:
        yield connection

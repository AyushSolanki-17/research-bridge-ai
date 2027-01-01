"""Saves the local database in a file, and puts such a file back.

PostgreSQL's own tools do the work. They run inside the database container of compose.yaml, so
they always have the same version as the server and nothing else must be installed.
"""

import logging
import os
import subprocess
import tarfile
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import BinaryIO

from sqlalchemy import URL, Connection, NullPool, create_engine
from sqlalchemy.exc import DBAPIError, OperationalError

from research_bridge_server.database.exceptions import (
    BackupFailed,
    DatabaseError,
    DatabaseInUse,
    DatabaseUnavailable,
    RestoreFailed,
    short_reason,
)
from research_bridge_server.database.in_use import restore_runs
from research_bridge_server.database.system_catalog import database_exists, is_connected
from research_bridge_server.database.upgrade import upgrade_database

logger = logging.getLogger(__name__)

_LOCAL_HOSTS = frozenset({"127.0.0.1", "localhost"})
_LOCAL_PORT = 5433
_IN_CONTAINER = (
    "docker", "compose", "--project-name", "research-bridge", "exec", "--no-TTY", "database",
)  # fmt: skip
_ONLY_THE_OWNER = 0o600
_ONLY_THE_OWNER_FOLDER = 0o700


def back_up(address: URL, folder: Path) -> Path:
    """Save the whole database in a new file in the folder and return the file.

    The server may keep running. Raises BackupFailed, and then leaves no file behind.
    """
    _require_local(address, BackupFailed)
    file = folder / f"{address.database}-{_time_stamp()}.dump"
    try:
        folder.mkdir(parents=True, exist_ok=True, mode=_ONLY_THE_OWNER_FOLDER)
        output = file.open("xb")
    except FileExistsError as error:
        raise BackupFailed(f"{file} exists already. Wait a second and try again.") from error
    except OSError as error:
        raise BackupFailed(f"Cannot write {file}: {error.strerror}.") from error

    try:
        with output:
            file.chmod(_ONLY_THE_OWNER)
            _dump(address, output)
    except BaseException:
        # Also after Ctrl+C: half a backup must never look like a whole one.
        file.unlink()
        raise
    _backup_files_dir(_files_dir(), file.with_suffix(".files.tar.gz"))
    logger.info("backup written to %s", file)
    return file


def restore(address: URL, file: Path) -> None:
    """Replace the database with the backup, upgraded to the tables this code needs.

    The backup is first restored beside the old database. Only when that worked do the two swap
    names, in one step. The old database is kept under another name. Raises RestoreFailed,
    DatabaseInUse or DatabaseUnavailable, and then nothing has changed.
    """
    _require_local(address, RestoreFailed)
    if not file.is_file():
        raise RestoreFailed(f"There is no backup file {file}. `make restore file=...` needs one.")

    stamp = _time_stamp()
    old_name = f"{address.database}-old-{stamp}"
    new = address.set(database=f"{address.database}-new-{stamp}")
    with restore_runs(address), _maintenance_connection(address) as server:
        _refuse_if_connected(server, address)
        try:
            _fill(server, new, file)
            upgrade_database(new)
            kept_old = _swap(server, address, new, old_name)
        except BaseException:
            _drop(server, new)
            raise

    files_archive = file.with_suffix(".files.tar.gz")
    if files_archive.is_file():
        _restore_files_dir(files_archive, _files_dir())
    logger.info("restored %s into database %s", file, address.database)
    if kept_old:
        logger.info(
            "the old database is kept as %s. When you no longer need it, run: "
            "docker compose exec database dropdb -U %s %s",
            old_name, address.username, old_name,
        )  # fmt: skip


def _files_dir() -> Path:
    raw = os.environ.get("FILES_DIR", "").strip()
    return Path(raw).resolve() if raw else Path.home() / ".research-bridge" / "files"


def _backup_files_dir(files_dir: Path, archive_path: Path) -> None:
    if not files_dir.exists():
        return
    with tarfile.open(archive_path, "w:gz") as tar:
        for entry in sorted(files_dir.rglob("*")):
            if entry.is_file():
                tar.add(entry, arcname=str(entry.relative_to(files_dir)))


def _restore_files_dir(archive_path: Path, files_dir: Path) -> None:
    files_dir.mkdir(parents=True, exist_ok=True)
    root = files_dir.resolve()
    with tarfile.open(archive_path, "r:gz") as tar:
        for member in tar.getmembers():
            if not member.isfile():
                continue
            target = (root / member.name).resolve()
            if not target.is_relative_to(root):
                raise RestoreFailed(f"Refusing unsafe path in files backup: {member.name}")
            extracted = tar.extractfile(member)
            if extracted is not None:
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(extracted.read())


@contextmanager
def _maintenance_connection(address: URL) -> Iterator[Connection]:
    """Connect beside our database, because it cannot be renamed while we are inside it."""
    engine = create_engine(
        address.set(database="postgres"), poolclass=NullPool, isolation_level="AUTOCOMMIT"
    )
    try:
        connection = engine.connect()
    except OperationalError as error:
        raise DatabaseUnavailable(
            f"The database server does not answer: {short_reason(error)}. Run `make db-server`."
        ) from error
    with connection:
        yield connection


def _require_local(address: URL, failure: type[DatabaseError]) -> None:
    if address.host not in _LOCAL_HOSTS or address.port != _LOCAL_PORT:
        raise failure(
            f"This only works for the local database at 127.0.0.1:{_LOCAL_PORT}, and DATABASE_URL "
            f"names {address.host}:{address.port}."
        )


def _dump(address: URL, output: BinaryIO) -> None:
    command = [
        *_IN_CONTAINER, "pg_dump", "--format=custom",
        f"--username={address.username}", f"--dbname={address.database}",
    ]  # fmt: skip
    result = _run(command, BackupFailed, output=output)
    if result.returncode != 0:
        raise BackupFailed(f"PostgreSQL could not make the backup: {_first_error(result.stderr)}")


def _fill(server: Connection, new: URL, file: Path) -> None:
    server.exec_driver_sql(f"CREATE DATABASE {_quoted(server, new)}")
    command = [
        *_IN_CONTAINER, "pg_restore", "--exit-on-error", "--single-transaction", "--no-owner",
        f"--username={new.username}", f"--dbname={new.database}",
    ]  # fmt: skip
    with file.open("rb") as content:
        result = _run(command, RestoreFailed, content=content)
    if result.returncode != 0:
        raise RestoreFailed(f"{file} could not be restored: {_first_error(result.stderr)}")


def _run(
    command: list[str],
    failure: type[DatabaseError],
    content: BinaryIO | None = None,
    output: BinaryIO | None = None,
) -> subprocess.CompletedProcess[bytes]:
    try:
        # A list and no shell, so a name can never become a command.
        return subprocess.run(  # noqa: S603
            command,
            stdin=content or subprocess.DEVNULL,
            stdout=output or subprocess.DEVNULL,
            stderr=subprocess.PIPE,
            check=False,
        )
    except FileNotFoundError as error:
        raise failure("Docker is not installed. The local database runs in it.") from error


def _first_error(messages: bytes) -> str:
    """The first line says what failed. Later ones can hold a person's records."""
    lines = messages.decode(errors="replace").strip().splitlines()
    return lines[0] if lines else "it gave no reason."


def _refuse_if_connected(server: Connection, address: URL) -> None:
    if is_connected(server, address):
        raise DatabaseInUse(
            f"Another program is connected to database {address.database}. Close it, then try "
            "again."
        )


def _swap(server: Connection, address: URL, new: URL, old_name: str) -> bool:
    """Give the new database the old one's name. Returns whether there was an old one."""
    old_exists = database_exists(server, address)
    old = _quoted(server, address)
    steps = [f"ALTER DATABASE {_quoted(server, new)} RENAME TO {old}"]
    if old_exists:
        kept = _quoted(server, address.set(database=old_name))
        steps.insert(0, f"ALTER DATABASE {old} RENAME TO {kept}")
    try:
        # PostgreSQL runs several statements in one text as one transaction: both or neither.
        server.exec_driver_sql("; ".join(steps))
    except DBAPIError as error:
        raise RestoreFailed(
            f"The databases could not swap: {short_reason(error)}. "
            "Stop every program that uses the database, then try again."
        ) from error
    return old_exists


def _drop(server: Connection, database: URL) -> None:
    server.exec_driver_sql(f"DROP DATABASE IF EXISTS {_quoted(server, database)} WITH (FORCE)")


def _quoted(server: Connection, database: URL) -> str:
    return server.dialect.identifier_preparer.quote_identifier(str(database.database))


def _time_stamp() -> str:
    return datetime.now().astimezone().strftime("%Y%m%d-%H%M%S")

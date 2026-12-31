"""Tells a restore that a server runs, also when the server has no connection open.

A server keeps a shared lock on a small file, and a restore needs that lock for itself. The
operating system releases it when the program ends, also after a crash.
"""

import fcntl
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import quote

from sqlalchemy import URL

from research_bridge_server.database.exceptions import DatabaseInUse


@contextmanager
def server_runs(address: URL) -> Iterator[None]:
    """Hold this while the server runs. Raises DatabaseInUse during a restore."""
    refusal = f"Database {address.database} is being restored. Start the server when it is done."
    with _lock(address, fcntl.LOCK_SH, refusal):
        yield


@contextmanager
def restore_runs(address: URL) -> Iterator[None]:
    """Hold this during a restore. Raises DatabaseInUse if a server or another restore runs."""
    refusal = (
        f"A server or another restore uses database {address.database}. Stop the server (Ctrl+C "
        "in its window), then try again."
    )
    with _lock(address, fcntl.LOCK_EX, refusal):
        yield


@contextmanager
def _lock(address: URL, kind: int, refusal: str) -> Iterator[None]:
    folder = Path.home() / ".research-bridge" / "locks"
    folder.mkdir(parents=True, exist_ok=True)
    # The file stays, because removing it could split the lock in two.
    with (folder / quote(str(address.database), safe="")).open("w") as file:
        try:
            fcntl.flock(file, kind | fcntl.LOCK_NB)
        except BlockingIOError as error:
            raise DatabaseInUse(refusal) from error
        yield

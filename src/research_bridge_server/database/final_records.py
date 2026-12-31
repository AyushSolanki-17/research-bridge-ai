"""Lets a purge delete records that the database otherwise protects from every change."""

from collections.abc import Iterator
from contextlib import contextmanager

from sqlalchemy import Connection, text

# Fixed statements without any input. SQLAlchemy has no typed form for them.
_PAUSE = (
    "ALTER TABLE decisions DISABLE TRIGGER decisions_are_final",
    "ALTER TABLE ticket_history DISABLE TRIGGER ticket_history_is_final",
)
_RESUME = (
    "ALTER TABLE decisions ENABLE TRIGGER decisions_are_final",
    "ALTER TABLE ticket_history ENABLE TRIGGER ticket_history_is_final",
)


@contextmanager
def final_records_unlocked(connection: Connection) -> Iterator[None]:
    """Pause the protection inside this transaction. An error undoes the pause with the rest."""
    for statement in _PAUSE:
        connection.execute(text(statement))
    yield
    for statement in _RESUME:
        connection.execute(text(statement))

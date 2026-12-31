"""What other areas must hear about people."""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import Connection


@dataclass(frozen=True, slots=True)
class AccessReduced:
    """Event: a person was removed, or is not an owner any more."""

    organization_id: str
    person_id: str
    is_removed: bool
    at: datetime


type AccessListener = Callable[[Connection, AccessReduced], None]
"""Runs in the same transaction. If one fails, the person keeps everything, and we hear of it."""

"""What other areas can add to the life of a project paper."""

from collections.abc import Callable

from sqlalchemy import Connection

DeleteGuard = Callable[[Connection, str, str], None]
"""Gets the organization ID and paper ID, and raises if the paper is still needed."""

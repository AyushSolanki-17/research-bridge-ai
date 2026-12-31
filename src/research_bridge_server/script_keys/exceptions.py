"""Errors raised by script key management."""

from research_bridge_server.core.exceptions import (
    InvalidInputError,
    NotFoundError,
    PermissionDeniedError,
)


class ScriptKeyNotFound(NotFoundError):
    """There is no such script key in the person's organization."""


class ScriptKeyInvalid(InvalidInputError):
    """The script key input cannot be used."""


class ScriptKeyForbidden(PermissionDeniedError):
    """The script key cannot be used for this request."""

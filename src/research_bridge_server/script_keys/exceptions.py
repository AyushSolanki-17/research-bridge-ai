"""Errors raised by script key management."""

from research_bridge_server.core.exceptions import Forbidden, InputInvalid, NotFound


class ScriptKeyNotFound(NotFound):
    """There is no such script key in the person's organization."""


class ScriptKeyInvalid(InputInvalid):
    """The script key input cannot be used."""


class ScriptKeyForbidden(Forbidden):
    """The script key cannot be used for this request."""

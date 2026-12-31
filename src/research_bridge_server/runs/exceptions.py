"""Errors raised by the runs area."""

from research_bridge_server.core.exceptions import InputInvalid, NotFound, RefusedByRule


class RunNotFound(NotFound):
    """There is no such run in the person's organization."""


class RunResultNotFound(NotFound):
    """There is no such run result in the person's organization."""


class RunInvalid(InputInvalid):
    """The run or correction input cannot be used."""


class RunRefused(RefusedByRule):
    """A run rule refused the requested action."""


class RunIdTaken(RefusedByRule):
    """Another run already has the ID that a script chose."""

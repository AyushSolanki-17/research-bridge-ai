"""Errors raised by the runs area."""

from research_bridge_server.core.exceptions import ConflictError, InvalidInputError, NotFoundError


class RunNotFound(NotFoundError):
    """There is no such run in the person's organization."""


class RunResultNotFound(NotFoundError):
    """There is no such run result in the person's organization."""


class RunInvalid(InvalidInputError):
    """The run or correction input cannot be used."""


class RunRefused(ConflictError):
    """A run rule refused the requested action."""


class RunIdTaken(ConflictError):
    """Another run already has the ID that a script chose."""

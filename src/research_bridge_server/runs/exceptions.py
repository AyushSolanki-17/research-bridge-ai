"""Errors raised by the runs area."""

from research_bridge_server.core.exceptions import (
    Forbidden,
    InputInvalid,
    NotFound,
    RefusedByRule,
    TooManyAttempts,
)


class RunNotFound(NotFound):
    """There is no such run in the person's organization."""


class RunResultNotFound(NotFound):
    """There is no such run result in the person's organization."""


class RunInvalid(InputInvalid):
    """The run or correction input cannot be used."""


class RunRefused(RefusedByRule):
    """A run rule refused the requested action."""


class ScriptKeyForOtherProject(Forbidden):
    """The script key belongs to another project."""


class ProjectNotReceiving(RefusedByRule):
    """An archived or deleted project takes no new runs."""


class RunHasTooManyEvents(TooManyAttempts):
    """The run reached the most events that one run may have."""

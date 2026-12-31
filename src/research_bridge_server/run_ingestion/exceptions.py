"""What can go wrong when runs come in."""

from research_bridge_server.core.exceptions import (
    Forbidden,
    InputInvalid,
    RefusedByRule,
    TooManyAttempts,
    Unauthorized,
)


class SenderUnknown(Unauthorized):
    """The request has no script key that works."""


class TooManyRequests(TooManyAttempts):
    """The script key sent too many requests in one minute."""


class RequestUnreadable(InputInvalid):
    """The body of a script's request cannot be read."""


class FileUnusable(InputInvalid):
    """The uploaded file cannot be imported."""


class TargetUnknown(InputInvalid):
    """The event names no ticket or experiment that exists."""


class ScriptKeyForOtherProject(Forbidden):
    """The script key belongs to another project."""


class ProjectNotReceiving(RefusedByRule):
    """An archived or deleted project takes no new runs."""


class RunHasTooManyEvents(TooManyAttempts):
    """The run reached the most events that one run may have."""

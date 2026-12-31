"""What can go wrong when runs come in."""

from research_bridge_server.core.exceptions import (
    AuthenticationError,
    ConflictError,
    InvalidInputError,
    PermissionDeniedError,
    RateLimitError,
)


class SenderUnknown(AuthenticationError):
    """The request has no script key that works."""


class TooManyRequests(RateLimitError):
    """The script key sent too many requests in one minute."""


class RequestUnreadable(InvalidInputError):
    """The body of a script's request cannot be read."""


class FileUnusable(InvalidInputError):
    """The uploaded file cannot be imported."""


class TargetUnknown(InvalidInputError):
    """The event names no ticket or experiment that exists."""


class ScriptKeyForOtherProject(PermissionDeniedError):
    """The script key belongs to another project."""


class ProjectNotReceiving(ConflictError):
    """An archived or deleted project takes no new runs."""


class RunHasTooManyEvents(RateLimitError):
    """The run reached the most events that one run may have."""

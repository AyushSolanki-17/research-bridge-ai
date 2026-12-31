"""The kinds of refusal that every area shares. Each area adds its own errors to these.

Every message is safe to show: it says what happened and what to do, and repeats no private text.
"""

import re

_WORD_START = re.compile(r"(?<!^)(?=[A-Z])")


class AppError(Exception):
    """The product refused a request.

    Its `code` comes from the class name: `TicketNotFound` is `ticket_not_found`. Programs decide
    by the code, so renaming a class changes the API.
    """

    code = "app"

    def __init_subclass__(cls) -> None:
        super().__init_subclass__()
        cls.code = _WORD_START.sub("_", cls.__name__.removesuffix("Error")).lower()


class NotFoundError(AppError):
    """There is no such record in the person's organization."""


class ConflictError(AppError):
    """The request is clear, but a rule does not allow it now."""


class InvalidInputError(AppError):
    """The request has a value that cannot be used."""


class AuthenticationError(AppError):
    """The request needs a valid signed-in session."""


class PermissionDeniedError(AppError):
    """The person is not allowed to do this."""


class RateLimitError(AppError):
    """Too many attempts happened in a short time. Never tell the caller how many are allowed."""


class ExternalServiceError(AppError):
    """A service that we depend on did not do its part."""

    def __init__(self, message: str, *, status: int = 502) -> None:
        super().__init__(message)
        self.status = status

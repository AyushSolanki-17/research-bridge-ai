"""The kinds of refusal that every area shares. Each area adds its own errors to these.

Every message is safe to show: it says what happened and what to do, and repeats no private text.
"""


class ProductError(Exception):
    """The product refused a request."""


class NotFound(ProductError):
    """There is no such record in the person's organization."""


class RefusedByRule(ProductError):
    """The request is clear, but a rule does not allow it now."""


class InputInvalid(ProductError):
    """The request has a value that cannot be used."""


class Unauthorized(ProductError):
    """The request needs a valid signed-in session."""


class Forbidden(ProductError):
    """The person is not allowed to do this."""


class TooManyAttempts(ProductError):
    """Too many failed attempts happened in a short time."""

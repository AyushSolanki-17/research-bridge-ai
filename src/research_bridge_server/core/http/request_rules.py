"""What the gate must know about scripts before any route runs."""

RECEIVING_PATH = "/api/otlp/v1/logs"
"""The only address that a script key opens."""

MAX_REQUEST_BYTES = 5 * 1024 * 1024


def is_script_key_header(authorization: str | None) -> bool:
    """Return True if an Authorization header holds a Bearer token."""
    if not authorization:
        return False
    return authorization.strip().lower().startswith("bearer ")

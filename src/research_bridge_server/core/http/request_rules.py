"""What the gate must know about scripts before any route runs."""

RECEIVING_PATH = "/api/otlp/v1/logs"
"""The only address that a script key opens."""

_MEGABYTE = 1024 * 1024
MAX_REQUEST_BYTES = 5 * _MEGABYTE
"""The most that a script sends at once."""

_MAX_IMPORT_BYTES = 200 * _MEGABYTE
_MAX_ARTIFACT_BYTES = 30 * _MEGABYTE
_MAX_OTHER_BYTES = 10 * _MEGABYTE
_IMPORT_PATH_END = "/runs/import"


def most_bytes_for(path: str) -> int:
    """Return how large the body of a request to this address may be."""
    if path == RECEIVING_PATH:
        return MAX_REQUEST_BYTES
    if path.endswith(_IMPORT_PATH_END):
        return _MAX_IMPORT_BYTES
    if path.endswith("/artifacts") or ("/artifacts/" in path and path.endswith("/versions")):
        return _MAX_ARTIFACT_BYTES
    return _MAX_OTHER_BYTES


def describe_too_large(path: str) -> str:
    """Say what to do, but not how large a body may be."""
    what_to_do = "Send smaller batches." if path == RECEIVING_PATH else "Send less at once."
    return f"The request is too large. {what_to_do}"


def is_script_key_header(authorization: str | None) -> bool:
    """Return True if an Authorization header holds a Bearer token."""
    if not authorization:
        return False
    return authorization.strip().lower().startswith("bearer ")

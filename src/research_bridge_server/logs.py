"""How log lines look. Each one carries the ID of the request that caused it."""

import logging
import traceback
from contextvars import ContextVar

NO_REQUEST = "-"

current_request_id: ContextVar[str] = ContextVar("current_request_id", default=NO_REQUEST)
"""Python gives every request, and each thread it starts, its own value."""

_NOT_EXTRA = frozenset(vars(logging.makeLogRecord({}))) | {
    "message",
    "asctime",
    "request_id",
    "color_message",  # uvicorn repeats its message in colour
}


class RequestFormatter(logging.Formatter):
    """Writes time, level, request ID, logger, message and the IDs given in `extra`."""

    def __init__(self) -> None:
        super().__init__("%(asctime)s %(levelname)s [%(request_id)s] %(name)s: %(message)s")

    def format(self, record: logging.LogRecord) -> str:
        """Return the finished line."""
        extra = {name: value for name, value in vars(record).items() if name not in _NOT_EXTRA}
        request_id = current_request_id.get()
        record.request_id = request_id
        line = super().format(record)
        fields = "".join(f" {name}={value}" for name, value in extra.items())
        # A traceback has many lines. A search for the ID must find every one of them.
        return (line + fields).rstrip().replace("\n", f"\n[{request_id}] ")


LOG_CONFIG = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {"request": {"()": RequestFormatter}},
    "handlers": {"screen": {"class": "logging.StreamHandler", "formatter": "request"}},
    "root": {"level": "INFO", "handlers": ["screen"]},
}
"""Sends every log line, also those of libraries, through our format. The web server applies it
again in the new process that `make workspace` starts after each change."""


def describe_safely(error: BaseException) -> str:
    """Say which error it was and where, without its message, which can hold private text."""
    original = getattr(error, "orig", None)
    sqlstate = getattr(original, "sqlstate", None)
    code = f" (PostgreSQL {sqlstate})" if sqlstate else ""
    places = "".join(traceback.format_tb(error.__traceback__))
    return f"{type(error).__name__}{code} at:\n{places}"

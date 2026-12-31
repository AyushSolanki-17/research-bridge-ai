"""How log lines look. Each one carries the ID of the request that caused it."""

import json
import logging
import traceback
from contextvars import ContextVar
from datetime import UTC, datetime
from typing import Any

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
        extra = _extra_of(record)
        request_id = current_request_id.get()
        record.request_id = request_id
        line = super().format(record)
        fields = "".join(f" {name}={value}" for name, value in extra.items())
        # A traceback has many lines. A search for the ID must find every one of them.
        return (line + fields).rstrip().replace("\n", f"\n[{request_id}] ")


class JsonFormatter(logging.Formatter):
    """Writes one JSON object on each line, for programs that collect and search logs."""

    def format(self, record: logging.LogRecord) -> str:
        """Return the finished line. Text from outside cannot start a new one."""
        line = _extra_of(record) | {
            "time": datetime.fromtimestamp(record.created, UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
            "request_id": current_request_id.get(),
        }
        if record.exc_info:
            line["traceback"] = self.formatException(record.exc_info)
        return json.dumps(line, default=str)


def _extra_of(record: logging.LogRecord) -> dict[str, object]:
    return {name: value for name, value in vars(record).items() if name not in _NOT_EXTRA}


def _config_with(formatter: type[logging.Formatter]) -> dict[str, Any]:
    return {
        "version": 1,
        "disable_existing_loggers": False,
        "formatters": {"request": {"()": formatter}},
        "handlers": {"screen": {"class": "logging.StreamHandler", "formatter": "request"}},
        "root": {"level": "INFO", "handlers": ["screen"]},
    }


LOG_CONFIG = _config_with(RequestFormatter)
"""Sends every log line, also those of libraries, through our format. The web server applies it
again in the new process that `--reload` starts after each change."""

JSON_LOG_CONFIG = _config_with(JsonFormatter)
"""The same lines for a shared server."""


def describe_safely(error: BaseException) -> str:
    """Say which error it was and where, without its message, which can hold private text."""
    original = getattr(error, "orig", None)
    sqlstate = getattr(original, "sqlstate", None)
    code = f" (PostgreSQL {sqlstate})" if sqlstate else ""
    places = "".join(traceback.format_tb(error.__traceback__))
    return f"{type(error).__name__}{code} at:\n{places}"

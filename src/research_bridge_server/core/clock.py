"""The time. It is injected, so that a test can choose it."""

from datetime import datetime

from fastapi import Request


def system_time() -> datetime:
    """Now, in this computer's time zone, which decides what "today" is."""
    return datetime.now().astimezone()


def current_time(request: Request) -> datetime:
    """The time from the clock that the application was started with."""
    now: datetime = request.app.state.clock()
    return now

"""Refuses a request whose body is too large, before the server keeps it in memory."""

from starlette.datastructures import Headers
from starlette.exceptions import HTTPException
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from research_bridge_server.core.http.exception_handlers import error_answer
from research_bridge_server.core.http.request_rules import describe_too_large, most_bytes_for

_TOO_LARGE = 413


class LimitedBody:
    """ASGI middleware that counts the bytes of a body while they arrive.

    The length that a client announces is only a hint: a request can leave it out.
    """

    def __init__(self, app: ASGIApp) -> None:
        self._app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        """Handle one request."""
        path = scope["path"]
        limit = most_bytes_for(path)
        if _announced_length(scope) > limit:
            await _discard_body(receive, limit * 2)
            await error_answer(_TOO_LARGE, describe_too_large(path))(scope, receive, send)
            return

        exchange = _Exchange(receive, send, limit)
        try:
            await self._app(scope, exchange.receive, exchange.send)
        except HTTPException:
            if not exchange.is_too_large:
                raise
        if exchange.is_too_large and not exchange.has_started:
            await error_answer(_TOO_LARGE, describe_too_large(path))(scope, receive, send)


class _Exchange:
    """The body coming in and the answer going out, for one request."""

    def __init__(self, receive: Receive, send: Send, limit: int) -> None:
        self._receive = receive
        self._send = send
        self._limit = limit
        self._seen = 0
        self.has_started = False

    @property
    def is_too_large(self) -> bool:
        """Whether more bytes came than allowed."""
        return self._seen > self._limit

    async def receive(self) -> Message:
        """Pass on the next part of the body. Raises HTTPException at the first byte too many."""
        message = await self._receive()
        self._seen += len(message.get("body", b""))
        if self.is_too_large:
            raise HTTPException(_TOO_LARGE)
        return message

    async def send(self, message: Message) -> None:
        """Hold back what the app says about an interrupted body. Our own answer is clearer."""
        if self.is_too_large and not self.has_started:
            return
        self.has_started = True
        await self._send(message)


def _announced_length(scope: Scope) -> int:
    try:
        return int(Headers(scope=scope).get("content-length", "0"))
    except ValueError:
        return 0


async def _discard_body(receive: Receive, most_bytes: int) -> None:
    """Read and drop the body, so that the client gets to read the answer."""
    seen = 0
    while seen < most_bytes:
        message = await receive()
        seen += len(message.get("body", b""))
        if message["type"] != "http.request" or not message.get("more_body", False):
            return

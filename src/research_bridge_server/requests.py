"""The gate that every request passes: it gives an ID, refuses strangers and logs one line."""

import logging
import re
import time
from ipaddress import ip_address
from urllib.parse import quote, urlsplit
from uuid import uuid4

from starlette.datastructures import Headers, MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from research_bridge_server.error_answers import error_answer
from research_bridge_server.logs import current_request_id, describe_safely
from research_bridge_server.settings import PublicAddress

logger = logging.getLogger(__name__)

_OWN_NAMES = frozenset({"localhost", "127.0.0.1"})
_READING_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})
# Whoever has one of these links can use it, so the log must not hold it.
_SECRET_IN_PATH = re.compile(r"^(/api/invitations/open|/invite|/reset-password)/.+")


class RequestGate:
    """ASGI middleware around the whole application.

    It also answers unexpected errors, because the web server would log their message, which can
    hold a person's text.
    """

    def __init__(self, app: ASGIApp, public_address: PublicAddress | None = None) -> None:
        self._app = app
        self._public_address = public_address

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        """Handle one request from start to end."""
        if scope["type"] != "http":
            await self._app(scope, receive, send)
            return

        request_id = uuid4().hex
        token = current_request_id.set(request_id)
        started_at = time.perf_counter()
        status = 0

        async def send_with_id(message: Message) -> None:
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
                MutableHeaders(scope=message)["X-Request-ID"] = request_id
            await send(message)

        try:
            await self._answer(scope, receive, send_with_id)
        except Exception as error:  # noqa: BLE001 (the last place that can answer and log it)
            logger.error("unexpected error: %s", describe_safely(error))  # noqa: TRY400
            if status == 0:
                answer = error_answer(
                    500, "Something went wrong here. Find the request ID in the server's log."
                )
                await answer(scope, receive, send_with_id)
        finally:
            milliseconds = round((time.perf_counter() - started_at) * 1000)
            # Never the query, which can hold private text. Quoted, so it stays on one line.
            path = quote(_SECRET_IN_PATH.sub(r"\1/[hidden]", scope["path"]), safe="/[]")
            logger.info("%s %s %s in %s ms", scope["method"], path, status, milliseconds)
            current_request_id.reset(token)

    async def _answer(self, scope: Scope, receive: Receive, send: Send) -> None:
        refusal = _why_refused(scope, self._public_address)
        if refusal:
            await error_answer(403, refusal)(scope, receive, send)
            return
        await self._app(scope, receive, send)


def _why_refused(scope: Scope, public_address: PublicAddress | None) -> str:
    """Return why this request may not enter, or an empty string."""
    headers = Headers(scope=scope)
    host = headers.get("host", "")
    if public_address is not None:
        return _why_server_refused(scope, headers, host, public_address)
    return _why_personal_refused(scope, headers, host)


def _why_personal_refused(scope: Scope, headers: Headers, host: str) -> str:
    client = scope.get("client")
    if client is None or not ip_address(client[0]).is_loopback:
        return "Only the computer that runs Research Bridge can open it."

    # Another website can point its own name at this computer. Its name is then in Host.
    if _host_name(host) not in _OWN_NAMES:
        port = _server_port(scope)
        return f"Open Research Bridge at http://127.0.0.1:{port} or http://localhost:{port}."

    origin = headers.get("origin")
    if scope["method"] in _READING_METHODS or origin is None:
        return ""
    if origin != f"{scope['scheme']}://{host}":
        return "Another website tried to change something here, so it was refused."
    return ""


def _why_server_refused(
    scope: Scope, headers: Headers, host: str, public_address: PublicAddress
) -> str:
    if _host_name(host) != public_address.hostname:
        return f"Open Research Bridge at {public_address.url}."
    if ":" in public_address.host and host != public_address.host:
        return f"Open Research Bridge at {public_address.url}."

    origin = headers.get("origin")
    if scope["method"] in _READING_METHODS or origin is None:
        return ""
    if origin != public_address.origin:
        return "Another website tried to change something here, so it was refused."
    return ""


def _server_port(scope: Scope) -> int:
    server = scope.get("server")
    if server is not None and server[1]:
        return int(server[1])
    return 8000


def _host_name(host: str) -> str | None:
    try:
        return urlsplit(f"//{host}").hostname
    except ValueError:
        return None

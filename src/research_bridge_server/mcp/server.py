"""The MCP server over Streamable HTTP at /mcp. Each area registers its own tools."""

from collections.abc import Callable, Sequence
from datetime import datetime

import anyio.to_thread
from fastapi import FastAPI
from mcp.server import MCPServer
from mcp.server.transport_security import TransportSecuritySettings
from sqlalchemy import Engine
from starlette.datastructures import Headers
from starlette.requests import Request
from starlette.types import Receive, Scope, Send

from research_bridge_server.agent_connections.exceptions import AgentUnauthorized
from research_bridge_server.agent_connections.models import AgentCaller
from research_bridge_server.agent_connections.service import authenticate_agent_token
from research_bridge_server.core.config import AppMode
from research_bridge_server.core.http.exception_handlers import error_answer
from research_bridge_server.database.engine import transaction
from research_bridge_server.mcp.tool_calls import OpenCall, calling_agent, open_tool_call


class AgentMCPServer:
    """Holds the MCPServer instance and its authenticated Streamable HTTP ASGI app."""

    def __init__(
        self, app: FastAPI, mode: AppMode, areas: Sequence[Callable[[MCPServer, OpenCall], None]]
    ) -> None:
        self._app = app
        self._mode = mode
        self._mcp = MCPServer(
            name="research-bridge",
            instructions=(
                "Take a queued task with take_task, read it with read_task, report progress or "
                "ask questions, and finish with report_result. Only a person can mark work Done."
            ),
        )
        for register in areas:
            register(self._mcp, lambda: open_tool_call(self._engine(), self._now()))
        self._http_app = self._mcp.streamable_http_app(
            streamable_http_path="/",
            stateless_http=True,
            transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=False),
        )

    @property
    def mcp(self) -> MCPServer:
        """The underlying MCPServer, whose session_manager runs in the app lifespan."""
        return self._mcp

    def _now(self) -> datetime:
        now: datetime = self._app.state.clock()
        return now

    def _engine(self) -> Engine:
        engine: Engine = self._app.state.engine
        return engine

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        """Authenticate the caller and dispatch one Streamable HTTP request."""
        if scope["type"] != "http":
            await self._http_app(scope, receive, send)
            return

        headers = Headers(scope=scope)
        auth_header = headers.get("authorization", "")
        token = _extract_bearer(auth_header)

        try:
            # In a thread: a database that waits must not stop every other request.
            caller = await anyio.to_thread.run_sync(self._resolve_caller, token, Request(scope))
        except AgentUnauthorized as error:
            await error_answer(401, str(error))(scope, receive, send)
            return

        reset_token = calling_agent.set(caller)
        sub_scope = dict(scope)
        sub_scope["path"] = "/"
        sub_scope["raw_path"] = b"/"
        try:
            await self._http_app(sub_scope, receive, send)
        finally:
            calling_agent.reset(reset_token)

    def _resolve_caller(self, token: str | None, request: Request) -> AgentCaller:
        if token is not None:
            with transaction(self._engine()) as connection:
                return authenticate_agent_token(connection, token, self._now())
        if self._mode is AppMode.SERVER:
            raise AgentUnauthorized("An agent token is required to call /mcp in server mode.")
        person = self._app.state.accounts.identify(request, None, self._now())
        if person is None:
            raise AgentUnauthorized("Sign in to continue.")
        return AgentCaller(person=person)


def _extract_bearer(header: str) -> str | None:
    if not header:
        return None
    scheme, _, value = header.partition(" ")
    if scheme.lower() != "bearer":
        return ""
    # "Bearer" with nothing after it is what a settings file sends when the variable is not set.
    return value.strip() or None

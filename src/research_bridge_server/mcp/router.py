"""The web address of the MCP server for agents: /mcp."""

from fastapi import FastAPI
from starlette.routing import Mount
from starlette.types import ASGIApp, Receive, Scope, Send

from research_bridge_server.core.config import AppMode
from research_bridge_server.mcp.server import AgentMCPServer
from research_bridge_server.mcp.tool_calls import RegisterTools


def mount_mcp(app: FastAPI, mode: AppMode, tools: tuple[RegisterTools, ...]) -> AgentMCPServer:
    """Create the MCP server with the tools of each area and serve it at /mcp."""
    server = AgentMCPServer(app, mode, tools)
    app.state.mcp = server

    async def answer(scope: Scope, receive: Receive, send: Send) -> None:
        await server(scope, receive, send)

    # Match both /mcp and /mcp/ without a 307 redirect that drops POST clients.
    app.routes.insert(0, Mount("/mcp", app=answer))
    app.add_middleware(_AddMissingSlash)
    return server


class _AddMissingSlash:
    """Rewrites exact /mcp requests to /mcp/ so that they are not redirected."""

    def __init__(self, app: ASGIApp) -> None:
        self._app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http" and scope["path"] == "/mcp":
            scope = {**scope, "path": "/mcp/", "raw_path": b"/mcp/"}
        await self._app(scope, receive, send)

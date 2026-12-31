"""One tool call: who calls, in which transaction, and how a refusal is told to the agent."""

from collections.abc import Callable, Iterator
from contextlib import AbstractContextManager, contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from datetime import datetime

from mcp.server import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from sqlalchemy import Connection, Engine
from sqlalchemy.exc import DataError

from research_bridge_server.agent_connections.models import AgentCaller
from research_bridge_server.core.exceptions import ProductError
from research_bridge_server.database.engine import transaction

# Set by the server after it checked the token, for the time of one request.
calling_agent: ContextVar[AgentCaller] = ContextVar("calling_agent")


@dataclass(frozen=True, slots=True)
class ToolCall:
    """What a tool needs to build its service."""

    connection: Connection
    caller: AgentCaller
    now: datetime


type OpenCall = Callable[[], AbstractContextManager[ToolCall]]

type RegisterTools = Callable[[MCPServer, OpenCall], None]
"""Adds the tools of one area to the server."""


@contextmanager
def open_tool_call(engine: Engine, now: datetime) -> Iterator[ToolCall]:
    """Work in one transaction. A refusal undoes everything and is shown to the agent."""
    try:
        with transaction(engine) as connection:
            yield ToolCall(connection, calling_agent.get(), now)
    except ProductError as error:
        raise ToolError(str(error)) from error
    except DataError as error:
        raise ToolError("The request has a character or number that cannot be saved.") from error

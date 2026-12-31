"""The web application: puts the parts together. Each area has its own routes."""

import logging
import os
from collections.abc import AsyncIterator, Mapping
from contextlib import asynccontextmanager
from importlib.metadata import PackageNotFoundError
from importlib.metadata import version as package_version

from fastapi import Depends, FastAPI
from sqlalchemy import text
from starlette.routing import Mount
from starlette.types import Lifespan, Receive, Scope, Send

from research_bridge_server.agent_connections.router import router as agent_connections
from research_bridge_server.agent_connections.service import revoke_tokens_of
from research_bridge_server.agent_tasks.listeners import follow_board_move, list_run_under_task
from research_bridge_server.agent_tasks.router import router as agent_tasks
from research_bridge_server.agent_tasks.tools import register_task_tools
from research_bridge_server.authentication.dependencies import (
    LocalAccounts,
    PasswordAccounts,
    password_accounts,
)
from research_bridge_server.authentication.router import router as authentication
from research_bridge_server.authentication.service import end_sessions_of, ensure_setup_code
from research_bridge_server.claims.router import router as claims
from research_bridge_server.comments.router import router as comments
from research_bridge_server.core.clock import system_time
from research_bridge_server.core.config import AppMode, read_settings
from research_bridge_server.core.http.exception_handlers import add_error_answers
from research_bridge_server.core.http.middleware import RequestGate
from research_bridge_server.core.http.web_app import add_web_app
from research_bridge_server.core.identity import Accounts, current_person
from research_bridge_server.database.engine import open_engine, transaction
from research_bridge_server.database.in_use import server_runs
from research_bridge_server.epics.router import router as epics
from research_bridge_server.experiments.router import router as experiments
from research_bridge_server.invitations.router import router as invitations
from research_bridge_server.invitations.service import cancel_links_of
from research_bridge_server.manuscripts.router import router as manuscripts
from research_bridge_server.mcp.server import AgentMCPServer
from research_bridge_server.paper_search.openalex_client import OpenAlexError
from research_bridge_server.paper_search.router import lifespan as open_openalex
from research_bridge_server.paper_search.router import openalex_error
from research_bridge_server.paper_search.router import router as papers
from research_bridge_server.people.router import router as people
from research_bridge_server.project_papers.router import router as library
from research_bridge_server.projects.purge import daily_purge
from research_bridge_server.projects.router import router as projects
from research_bridge_server.research.router import router as research
from research_bridge_server.run_ingestion.import_router import router as run_imports
from research_bridge_server.run_ingestion.router import router as run_receive
from research_bridge_server.run_scoring.router import router as run_answers
from research_bridge_server.runs.provider import DatabaseResultProvider
from research_bridge_server.runs.router import router as runs
from research_bridge_server.script_keys.router import router as script_keys
from research_bridge_server.sprints.router import router as sprints
from research_bridge_server.suggestions.router import router as suggestions
from research_bridge_server.suggestions.tools import register_research_tools
from research_bridge_server.tickets.router import router as tickets
from research_bridge_server.tickets.sprint_progress import TicketSprintProgress
from research_bridge_server.traceability.builtin import register_builtin_kinds
from research_bridge_server.traceability.router import router as links
from research_bridge_server.work_summary.router import router as home

logger = logging.getLogger("research_bridge_server")


def create_app(
    environment: Mapping[str, str] = os.environ,
    accounts: Accounts | None = None,
) -> FastAPI:
    """Factory: build the application. Raises SettingsInvalid if it must not run here."""
    settings = read_settings(environment)
    engine = open_engine(settings.database)
    active_accounts = accounts or _default_accounts(settings.mode, settings.public_address)

    mcp_holder: list[AgentMCPServer] = []

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        with server_runs(settings.database):
            if settings.mode == AppMode.SERVER:
                _announce_setup_code(engine)
            async with (
                daily_purge(engine),
                open_openalex(app),
                mcp_holder[0].mcp.session_manager.run(),
            ):
                yield
        engine.dispose()

    app = _new_app(settings.mode, lifespan)
    _configure_app(app, engine, active_accounts, settings.public_address)
    mcp_server = _setup_mcp(app, settings.mode)
    mcp_holder.append(mcp_server)

    signed_in = [Depends(current_person)]

    @app.get("/api/health", dependencies=signed_in)
    def health() -> dict[str, str]:
        """Shows that the server and its database answer."""
        with transaction(engine) as connection:
            connection.execute(text("SELECT 1"))
        return {"status": "ok", "database": "ok"}

    @app.get("/api/reachable")
    def reachable() -> dict[str, str | bool]:
        """Public check showing whether the server answers and requires sign-in."""
        return {
            "name": "Research Bridge",
            "version": _app_version(),
            "needs_sign_in": settings.mode == AppMode.SERVER,
        }

    register_builtin_kinds()
    _include_routers(app, signed_in)
    if settings.web_folder:
        add_web_app(app, settings.web_folder)
    return app


def _configure_app(
    app: FastAPI, engine: object, accounts: Accounts, public_address: object | None
) -> None:
    app.state.public_address = public_address
    app.state.engine = engine
    app.state.accounts = accounts
    app.state.clock = system_time
    app.state.access_listeners = (end_sessions_of, cancel_links_of, revoke_tokens_of)
    app.state.result_provider = DatabaseResultProvider
    app.state.run_listeners = (list_run_under_task,)
    app.state.after_ticket_move = (follow_board_move,)
    app.state.sprint_progress = TicketSprintProgress
    app.add_middleware(RequestGate, public_address=public_address)  # type: ignore[arg-type]
    add_error_answers(app)
    app.add_exception_handler(OpenAlexError, openalex_error)  # type: ignore[arg-type]


def _setup_mcp(app: FastAPI, mode: AppMode) -> AgentMCPServer:
    mcp_server = AgentMCPServer(app, mode, (register_task_tools, register_research_tools))
    app.state.mcp = mcp_server
    _mount_mcp(app, mcp_server)
    return mcp_server


def _mount_mcp(app: FastAPI, mcp_server: AgentMCPServer) -> None:
    async def mcp_asgi(scope: Scope, receive: Receive, send: Send) -> None:
        await mcp_server(scope, receive, send)

    # Match both /mcp and /mcp/ without a 307 redirect that drops POST clients.
    app.routes.insert(0, Mount("/mcp", app=mcp_asgi))
    app.add_middleware(_NormalizeMcpPath)


class _NormalizeMcpPath:
    """Rewrites exact /mcp requests to /mcp/ so Starlette Mount does not send a 307 redirect."""

    def __init__(self, app: object) -> None:
        self._app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http" and scope["path"] == "/mcp":
            scope = dict(scope)
            scope["path"] = "/mcp/"
            scope["raw_path"] = b"/mcp/"
        await self._app(scope, receive, send)  # type: ignore[operator]


def _include_routers(app: FastAPI, signed_in: list[object]) -> None:
    # These decide for themselves who may enter.
    for router in (authentication, invitations, run_receive):
        app.include_router(router)
    app.include_router(people, dependencies=[Depends(password_accounts)])
    for router in (
        papers,
        home,
        projects,
        tickets,
        sprints,
        research,
        library,
        experiments,
        claims,
        manuscripts,
        epics,
        links,
        runs,
        run_imports,
        run_answers,
        script_keys,
        comments,
        agent_connections,
        agent_tasks,
        suggestions,
    ):
        app.include_router(router, dependencies=signed_in)  # type: ignore[arg-type]


def _new_app(mode: AppMode, lifespan: Lifespan[FastAPI]) -> FastAPI:
    # The description of the API is for your own computer. A shared server shows nothing unasked.
    described = mode == AppMode.PERSONAL
    return FastAPI(
        title="Research Bridge",
        lifespan=lifespan,
        docs_url="/docs" if described else None,
        redoc_url="/redoc" if described else None,
        openapi_url="/openapi.json" if described else None,
    )


def _app_version() -> str:
    try:
        return package_version("research-bridge-server")
    except PackageNotFoundError:
        return "0.2.0"


def _default_accounts(mode: AppMode, public_address: object | None) -> Accounts:
    if mode == AppMode.SERVER:
        cookie_secure = bool(getattr(public_address, "cookie_secure", True))
        return PasswordAccounts(cookie_secure=cookie_secure)
    return LocalAccounts()


def _announce_setup_code(engine: object) -> None:
    with transaction(engine) as connection:  # type: ignore[arg-type]
        code = ensure_setup_code(connection)
    if code is not None:
        logger.info("First-time setup code: %s", code)

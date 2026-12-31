"""The web application: puts the parts together. `registry.py` lists the areas."""

import logging
import os
from collections.abc import AsyncIterator, Callable, Mapping
from contextlib import AbstractAsyncContextManager, asynccontextmanager

from fastapi import FastAPI
from sqlalchemy import Engine

from research_bridge_server.authentication.dependencies import LocalAccounts, PasswordAccounts
from research_bridge_server.authentication.service import ensure_setup_code
from research_bridge_server.core.clock import system_time
from research_bridge_server.core.config import AppMode, Settings, read_settings
from research_bridge_server.core.http.exception_handlers import add_error_answers
from research_bridge_server.core.http.middleware import RequestGate
from research_bridge_server.core.http.web_app import add_web_app
from research_bridge_server.core.identity import Accounts
from research_bridge_server.database.engine import open_engine, transaction
from research_bridge_server.database.in_use import server_runs
from research_bridge_server.mcp.router import mount_mcp
from research_bridge_server.paper_search.openalex_client import OpenAlexError
from research_bridge_server.paper_search.router import lifespan as open_openalex
from research_bridge_server.paper_search.router import openalex_error
from research_bridge_server.projects.purge import daily_purge
from research_bridge_server.registry import AGENT_TOOLS, add_routes, connect_areas

logger = logging.getLogger("research_bridge_server")


def create_app(
    environment: Mapping[str, str] = os.environ,
    accounts: Accounts | None = None,
) -> FastAPI:
    """Factory: build the application. Raises SettingsInvalid if it must not run here."""
    settings = read_settings(environment)
    engine = open_engine(settings.database)
    app = _new_app(settings, engine)
    app.state.mode = settings.mode
    app.state.public_address = settings.public_address
    app.state.engine = engine
    app.state.accounts = accounts or _default_accounts(settings)
    app.state.clock = system_time
    connect_areas(app)
    app.add_middleware(RequestGate, public_address=settings.public_address)
    add_error_answers(app)
    app.add_exception_handler(OpenAlexError, openalex_error)  # type: ignore[arg-type]
    mount_mcp(app, settings.mode, AGENT_TOOLS)
    add_routes(app)
    if settings.web_folder:
        add_web_app(app, settings.web_folder)
    return app


def _new_app(settings: Settings, engine: Engine) -> FastAPI:
    # The description of the API is for your own computer. A shared server shows nothing unasked.
    described = settings.mode == AppMode.PERSONAL
    return FastAPI(
        title="Research Bridge",
        lifespan=_lifespan(settings, engine),
        docs_url="/docs" if described else None,
        redoc_url="/redoc" if described else None,
        openapi_url="/openapi.json" if described else None,
    )


def _lifespan(
    settings: Settings, engine: Engine
) -> Callable[[FastAPI], AbstractAsyncContextManager[None]]:
    """Return what must be open while the server runs."""

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        with server_runs(settings.database):
            if settings.mode == AppMode.SERVER:
                _announce_setup_code(engine)
            async with (
                daily_purge(engine),
                open_openalex(app),
                app.state.mcp.mcp.session_manager.run(),
            ):
                yield
        engine.dispose()

    return lifespan


def _default_accounts(settings: Settings) -> Accounts:
    if settings.mode == AppMode.SERVER:
        address = settings.public_address
        return PasswordAccounts(cookie_secure=address is None or address.cookie_secure)
    return LocalAccounts()


def _announce_setup_code(engine: Engine) -> None:
    with transaction(engine) as connection:
        code = ensure_setup_code(connection)
    if code is not None:
        logger.info("First-time setup code: %s", code)

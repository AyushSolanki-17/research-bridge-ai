"""The web application: puts the parts together. Each area has its own routes."""

import logging
import os
from collections.abc import AsyncIterator, Mapping
from contextlib import asynccontextmanager
from importlib.metadata import PackageNotFoundError
from importlib.metadata import version as package_version

from fastapi import Depends, FastAPI
from sqlalchemy import text
from starlette.types import Lifespan

from research_bridge_server.accounts.auth import Accounts, LocalAccounts, PasswordAccounts
from research_bridge_server.accounts.people_routes import router as people_router
from research_bridge_server.accounts.person import current_person
from research_bridge_server.accounts.routes import router as accounts_router
from research_bridge_server.accounts.service import ensure_setup_code
from research_bridge_server.claims.routes import router as claims
from research_bridge_server.database.connection import open_engine, transaction
from research_bridge_server.database.in_use import server_runs
from research_bridge_server.epics.routes import router as epics
from research_bridge_server.error_answers import add_error_answers
from research_bridge_server.experiments.routes import router as experiments
from research_bridge_server.home.routes import router as home
from research_bridge_server.keys.routes import router as script_keys
from research_bridge_server.library.routes import router as library
from research_bridge_server.links.builtin import register_builtin_kinds
from research_bridge_server.links.routes import router as links
from research_bridge_server.manuscripts.routes import router as manuscripts
from research_bridge_server.papers.openalex import OpenAlexError
from research_bridge_server.papers.routes import lifespan as open_openalex
from research_bridge_server.papers.routes import openalex_error
from research_bridge_server.papers.routes import router as papers
from research_bridge_server.projects.purge import daily_purge
from research_bridge_server.projects.routes import router as projects
from research_bridge_server.requests import RequestGate
from research_bridge_server.research.routes import router as research
from research_bridge_server.runs.receive import router as run_receive
from research_bridge_server.runs.routes import router as runs
from research_bridge_server.settings import AppMode, read_settings
from research_bridge_server.tickets.routes import router as tickets
from research_bridge_server.tickets.sprint_routes import router as sprints
from research_bridge_server.web import add_web_app

logger = logging.getLogger("research_bridge_server")


def create_app(
    environment: Mapping[str, str] = os.environ,
    accounts: Accounts | None = None,
) -> FastAPI:
    """Factory: build the application. Raises SettingsInvalid if it must not run here."""
    settings = read_settings(environment)
    engine = open_engine(settings.database)
    active_accounts = accounts or _default_accounts(settings.mode, settings.public_address)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        with server_runs(settings.database):
            if settings.mode == AppMode.SERVER:
                _announce_setup_code(engine)
            async with daily_purge(engine), open_openalex(app):
                yield
        engine.dispose()

    app = _new_app(settings.mode, lifespan)
    app.state.public_address = settings.public_address
    app.state.engine = engine
    app.state.accounts = active_accounts
    app.add_middleware(RequestGate, public_address=settings.public_address)
    add_error_answers(app)
    app.add_exception_handler(OpenAlexError, openalex_error)  # type: ignore[arg-type]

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


def _include_routers(app: FastAPI, signed_in: list[object]) -> None:
    app.include_router(accounts_router)
    app.include_router(people_router)
    app.include_router(run_receive)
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
        script_keys,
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

"""The web application: puts the parts together. Each area has its own routes."""

import os
from collections.abc import AsyncIterator, Mapping
from contextlib import asynccontextmanager

from fastapi import FastAPI
from sqlalchemy import text

from research_bridge_server.claims.routes import router as claims
from research_bridge_server.database.connection import open_engine, transaction
from research_bridge_server.database.in_use import server_runs
from research_bridge_server.epics.routes import router as epics
from research_bridge_server.error_answers import add_error_answers
from research_bridge_server.experiments.routes import router as experiments
from research_bridge_server.home.routes import router as home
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
from research_bridge_server.settings import read_settings
from research_bridge_server.tickets.routes import router as tickets
from research_bridge_server.tickets.sprint_routes import router as sprints
from research_bridge_server.web import add_web_app


def create_app(environment: Mapping[str, str] = os.environ) -> FastAPI:
    """Factory: build the application. Raises SettingsInvalid if it must not run here."""
    settings = read_settings(environment)
    engine = open_engine(settings.database)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        with server_runs(settings.database):
            async with daily_purge(engine), open_openalex(app):
                yield
        engine.dispose()

    app = FastAPI(title="Research Bridge", lifespan=lifespan)
    app.state.engine = engine
    app.add_middleware(RequestGate)
    add_error_answers(app)
    app.add_exception_handler(OpenAlexError, openalex_error)  # type: ignore[arg-type]

    @app.get("/api/health")
    def health() -> dict[str, str]:
        """Shows that the server and its database answer."""
        with transaction(engine) as connection:
            connection.execute(text("SELECT 1"))
        return {"status": "ok", "database": "ok"}

    register_builtin_kinds()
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
    ):
        app.include_router(router)
    if settings.web_folder:
        add_web_app(app, settings.web_folder)
    return app

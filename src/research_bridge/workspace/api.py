"""The web application: puts the parts together. Each area has its own routes."""

import os
from collections.abc import AsyncIterator, Mapping
from contextlib import asynccontextmanager

from fastapi import FastAPI
from sqlalchemy import text

from research_bridge.api import lifespan as open_openalex
from research_bridge.api import openalex_error
from research_bridge.api import router as papers
from research_bridge.openalex import OpenAlexError
from research_bridge.workspace.database.connection import open_engine, transaction
from research_bridge.workspace.database.in_use import server_runs
from research_bridge.workspace.error_answers import add_error_answers
from research_bridge.workspace.home.routes import router as home
from research_bridge.workspace.projects.routes import router as projects
from research_bridge.workspace.requests import RequestGate
from research_bridge.workspace.settings import read_settings
from research_bridge.workspace.tickets.routes import router as tickets
from research_bridge.workspace.tickets.sprint_routes import router as sprints
from research_bridge.workspace.web import add_web_app


def create_app(environment: Mapping[str, str] = os.environ) -> FastAPI:
    """Factory: build the application. Raises SettingsInvalid if it must not run here."""
    settings = read_settings(environment)
    engine = open_engine(settings.database)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        with server_runs(settings.database):
            async with open_openalex(app):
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

    for router in (papers, home, projects, tickets, sprints):
        app.include_router(router)
    if settings.web_folder:
        add_web_app(app, settings.web_folder)
    return app

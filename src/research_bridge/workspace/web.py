"""Serves the built web app from the same address as the API."""

from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException


def add_web_app(app: FastAPI, folder: Path) -> None:
    """Serve the files of the web app. Call it last, because it takes every other address."""
    app.mount("/assets", StaticFiles(directory=folder / "assets", check_dir=False))

    @app.get("/{path:path}", include_in_schema=False)
    async def page(path: str) -> FileResponse:
        """The app reads the address itself, so each page is the same file."""
        if path == "api" or path.startswith("api/"):
            raise HTTPException(404)
        # The browser asks again each time, so it never runs an old version.
        return FileResponse(folder / "index.html", headers={"Cache-Control": "no-cache"})

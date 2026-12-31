"""The web server: API routes, plus the built web app when WEB_DIR is set."""

import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated

import httpx
from fastapi import APIRouter, Depends, FastAPI, HTTPException, Query, Request
from fastapi import Path as UrlPath
from fastapi.responses import FileResponse, JSONResponse

from research_bridge_server.core.http.exception_handlers import error_answer
from research_bridge_server.paper_search.cache_repository import FileCache
from research_bridge_server.paper_search.citation_map import (
    DEFAULT_PAPERS,
    MAX_PAPERS,
    MAX_STEPS,
    MIN_PAPERS,
    CitationMap,
    MapDirection,
    citation_map,
)
from research_bridge_server.paper_search.openalex_client import (
    ID_PATTERN,
    URL,
    OpenAlex,
    OpenAlexError,
    Paper,
    PaperList,
)

PaperId = Annotated[str, UrlPath(pattern=f"^{ID_PATTERN}$")]


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """Share one HTTP client and one file of saved answers while the server runs."""
    key = os.getenv("OPENALEX_API_KEY")
    headers = {"Authorization": f"Bearer {key}"} if key else {}
    cache = FileCache(os.getenv("CACHE_FILE", "cache.db"))
    async with httpx.AsyncClient(
        base_url=URL, headers=headers, timeout=15, follow_redirects=True
    ) as client:
        app.state.openalex = OpenAlex(client, cache)
        yield
    cache.close()


app = FastAPI(title="Research Bridge", lifespan=lifespan)


def get_openalex(request: Request) -> OpenAlex:
    """Give a route the shared OpenAlex reader."""
    openalex: OpenAlex = request.app.state.openalex
    return openalex


Papers = Annotated[OpenAlex, Depends(get_openalex)]


@app.exception_handler(OpenAlexError)
async def openalex_error(_request: Request, error: OpenAlexError) -> JSONResponse:
    """Turn a failure in OpenAlex into an answer the web app can show."""
    return error_answer(error.status, str(error))


router = APIRouter(prefix="/api", tags=["papers"])
"""The paper routes. The workspace server includes them too."""


@router.get("/search")
async def search(
    papers: Papers, q: Annotated[str, Query(min_length=2, max_length=300)]
) -> PaperList:
    """Find papers by title, topic, DOI or OpenAlex ID."""
    return await papers.search(q)


@router.get("/papers/{paper_id}")
async def paper(papers: Papers, paper_id: PaperId) -> Paper:
    """Return the details of one paper."""
    return await papers.paper(paper_id)


@router.get("/papers/{paper_id}/references")
async def references(papers: Papers, paper_id: PaperId) -> PaperList:
    """List the papers this one cites."""
    return await papers.references(paper_id)


@router.get("/papers/{paper_id}/citations")
async def citations(
    papers: Papers, paper_id: PaperId, page: Annotated[int, Query(ge=1, le=200)] = 1
) -> PaperList:
    """List one page of the papers that cite this one."""
    return await papers.citations(paper_id, page)


@router.get("/papers/{paper_id}/map")
async def paper_map(
    papers: Papers,
    paper_id: PaperId,
    direction: MapDirection = "both",
    steps: Annotated[int, Query(ge=1, le=MAX_STEPS)] = 1,
    limit: Annotated[int, Query(ge=MIN_PAPERS, le=MAX_PAPERS)] = DEFAULT_PAPERS,
) -> CitationMap:
    """Follow citations from this paper and return the papers and links found."""
    return await citation_map(papers, paper_id, direction, steps, limit)


app.include_router(router)


@app.get("/{path:path}", include_in_schema=False)
def web(path: str) -> FileResponse:
    """Serve the web app. Unknown paths get index.html because the browser does the routing."""
    folder = os.getenv("WEB_DIR")
    if not folder or path.startswith("api/"):
        raise HTTPException(404)
    root = Path(folder).resolve()
    file = (root / path).resolve()
    return FileResponse(
        file if file.is_file() and file.is_relative_to(root) else root / "index.html"
    )

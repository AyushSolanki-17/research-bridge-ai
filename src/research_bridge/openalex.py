"""Paper search, details and citations from OpenAlex."""

import asyncio
import re
from datetime import UTC, datetime
from http import HTTPStatus
from typing import Any, TypedDict

import httpx

from research_bridge.cache import Cache

URL = "https://api.openalex.org"
# Lists skip abstracts and reference lists, which make an answer about 1 MB larger.
LIST_FIELDS = (
    "id,doi,display_name,publication_year,authorships,primary_location,cited_by_count,is_retracted"
)
DETAIL_FIELDS = "best_oa_location,referenced_works,abstract_inverted_index"
BATCH = 100  # The most IDs OpenAlex accepts in one filter.
PAGE = 50
DOI = re.compile(r"(?:https?://(?:dx\.)?doi\.org/|doi:)?(10\.\d{4,9}/\S+)", re.I)
SEARCH_SYMBOLS = re.compile(r'[|?*~"]')  # OpenAlex rejects or reinterprets these.
WORK_ID = re.compile(r"(?:https?://openalex\.org/)?(W\d+)", re.I)


Json = dict[str, Any]
"""An answer from OpenAlex, before we choose the fields we need."""


class PaperSummary(TypedDict):
    """A paper as shown in lists. None means OpenAlex does not know."""

    id: str
    title: str | None
    year: int | None
    authors: list[str]
    venue: str | None
    cited_by_count: int | None
    retracted: bool | None
    doi: str | None
    source_url: str


class Paper(PaperSummary):
    """Everything we show about one paper."""

    abstract: str | None
    open_url: str | None
    reference_ids: list[str]
    fetched_at: str


class PaperList(TypedDict):
    """Papers found. `total` can be larger than the number of papers returned."""

    total: int
    papers: list[PaperSummary]


class OpenAlexError(Exception):
    """OpenAlex could not answer. The message is safe to show, and `status` is for HTTP."""

    def __init__(self, status: int, message: str) -> None:
        super().__init__(message)
        self.status = status


def short_id(url: str) -> str:
    """Return W123 from https://openalex.org/W123."""
    return url.rsplit("/", 1)[-1]


def abstract(index: dict[str, list[int]] | None) -> str | None:
    """OpenAlex stores abstracts as word positions. Put the words back in order."""
    words = sorted((place, word) for word, places in (index or {}).items() for place in places)
    return " ".join(word for _, word in words) or None


def to_paper(work: Json) -> PaperSummary:
    """Keep the fields we show. Missing values stay None so the page can say so."""
    place = work.get("primary_location") or {}
    return {
        "id": short_id(work["id"]),
        "title": work.get("display_name"),
        "year": work.get("publication_year"),
        "authors": [a["author"]["display_name"] for a in work.get("authorships") or []],
        "venue": (place.get("source") or {}).get("display_name"),
        "cited_by_count": work.get("cited_by_count"),
        "retracted": work.get("is_retracted"),
        "doi": work.get("doi"),
        "source_url": work["id"],
    }


class OpenAlex:
    """Reads papers from OpenAlex through a shared HTTP client and saves the answers."""

    def __init__(self, client: httpx.AsyncClient, cache: Cache) -> None:
        self.client = client
        self.cache = cache

    async def search(self, text: str) -> PaperList:
        """Find papers by title or topic. A DOI or OpenAlex ID finds that one paper."""
        if match := WORK_ID.fullmatch(text.strip()) or DOI.fullmatch(text.strip()):
            return {"total": 1, "papers": [await self.paper(match[1])]}
        text = " ".join(SEARCH_SYMBOLS.sub(" ", text).split())
        if not text:
            return {"total": 0, "papers": []}
        return await self._list(f"search:{text.lower()}", {"search": text, "per_page": 20})

    async def paper(self, paper_id: str) -> Paper:
        """Details of one paper, by DOI or OpenAlex ID."""
        is_doi = paper_id.startswith("10.")
        key = f"paper:{paper_id.lower() if is_doi else paper_id.upper()}"
        saved: Paper | None = await self.cache.get(key)
        if saved:
            return saved
        path = f"/works/doi:{paper_id}" if is_doi else f"/works/{paper_id.upper()}"
        work = await self._get(path, {"select": f"{LIST_FIELDS},{DETAIL_FIELDS}"})
        open_copy = work.get("best_oa_location") or {}
        paper: Paper = {
            **to_paper(work),
            "abstract": abstract(work.get("abstract_inverted_index")),
            "open_url": open_copy.get("pdf_url") or open_copy.get("landing_page_url"),
            "reference_ids": [short_id(r) for r in work.get("referenced_works") or []],
            "fetched_at": datetime.now(UTC).isoformat(),
        }
        await self.cache.put(key, paper)
        return paper

    async def references(self, paper_id: str) -> PaperList:
        """Papers this one cites, most cited first.

        `total` can be larger than the number of papers, because OpenAlex does not
        return every ID that it lists.
        """
        key = f"references:{paper_id.upper()}"
        saved: PaperList | None = await self.cache.get(key)
        if saved:
            return saved
        ids = (await self.paper(paper_id))["reference_ids"]
        answers = await asyncio.gather(
            *(
                self._get(
                    "/works",
                    {
                        "filter": f"openalex:{'|'.join(ids[n : n + BATCH])}",
                        "per_page": BATCH,
                        "select": LIST_FIELDS,
                    },
                )
                for n in range(0, len(ids), BATCH)
            )
        )
        papers = [to_paper(work) for answer in answers for work in answer["results"]]
        papers.sort(key=lambda paper: paper["cited_by_count"] or 0, reverse=True)
        result: PaperList = {"total": len(ids), "papers": papers}
        await self.cache.put(key, result)
        return result

    async def citations(self, paper_id: str, page: int = 1) -> PaperList:
        """Papers that cite this one, most cited first."""
        paper_id = paper_id.upper()
        return await self._list(
            f"citations:{paper_id}:{page}",
            {
                "filter": f"cites:{paper_id}",
                "sort": "cited_by_count:desc",
                "per_page": PAGE,
                "page": page,
            },
        )

    async def _list(self, key: str, params: Json) -> PaperList:
        saved: PaperList | None = await self.cache.get(key)
        if saved:
            return saved
        answer = await self._get("/works", params | {"select": LIST_FIELDS})
        result: PaperList = {
            "total": answer["meta"]["count"],
            "papers": [to_paper(work) for work in answer["results"]],
        }
        await self.cache.put(key, result)
        return result

    async def _get(self, path: str, params: Json) -> Json:
        for last_try in (False, True):
            try:
                response = await self.client.get(path, params=params)
            except httpx.TransportError as error:
                if last_try:
                    raise OpenAlexError(502, "OpenAlex did not answer. Try again.") from error
                continue
            if response.is_server_error and not last_try:
                continue
            break
        if response.status_code == HTTPStatus.NOT_FOUND:
            raise OpenAlexError(404, "OpenAlex has no paper with this ID.")
        if response.status_code == HTTPStatus.TOO_MANY_REQUESTS:
            raise OpenAlexError(
                429, "OpenAlex is limiting requests. Try again shortly, or add a free API key."
            )
        if response.is_error:
            raise OpenAlexError(502, f"OpenAlex returned an error ({response.status_code}).")
        answer: Json = response.json()
        return answer

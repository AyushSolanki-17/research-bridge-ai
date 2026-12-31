"""Follow citations for one to three steps from a starting paper."""

import asyncio
from collections.abc import Iterable
from dataclasses import dataclass
from itertools import batched
from typing import Literal, TypedDict

from research_bridge_server.paper_search.openalex_client import (
    BATCH,
    SOURCE,
    Direction,
    LinkedPapers,
    OpenAlex,
    OpenAlexError,
    Paper,
    PaperSummary,
    summary_of,
)

MAX_STEPS = 3
MIN_PAPERS = 2  # The starting paper and one more.
MAX_PAPERS = 200
DEFAULT_PAPERS = 100

MapDirection = Literal["cites", "cited_by", "both"]
StopReason = Literal["limit", "error"]


class MapPaper(PaperSummary):
    """A paper on the map. `step` is 0 for the starting paper."""

    step: int


class Link(TypedDict):
    """One paper refers to another, as reported by `source`. It does not mean agreement."""

    citing_id: str
    cited_id: str
    source: str
    record_id: str
    fetched_at: str


class CitationMap(TypedDict):
    """Papers and the links between them, with the reason if some are missing.

    `unavailable_references` counts papers that OpenAlex lists as references but does not
    return. It is None when the map stopped early, because it cannot be known then.
    """

    start_id: str
    direction: MapDirection
    steps: int
    limit: int
    complete: bool
    stopped_by: StopReason | None
    message: str | None
    unavailable_references: int | None
    papers: list[MapPaper]
    links: list[Link]


@dataclass(frozen=True, slots=True)
class Found:
    """What one group of requests returned, and why it may not be everything."""

    answers: list[LinkedPapers]
    has_more: bool = False
    error: OpenAlexError | None = None


@dataclass(frozen=True, slots=True)
class Stop:
    """Why the map ended before every step was finished."""

    reason: StopReason
    message: str


class GrowingMap:
    """The papers found so far. It never holds more than `limit` papers."""

    def __init__(self, start: Paper, limit: int) -> None:
        self.start_id = start["id"]
        self.limit = limit
        self.papers: dict[str, MapPaper] = {start["id"]: {**summary_of(start), "step": 0}}
        self.references = {start["id"]: start["reference_ids"]}
        self.reference_fetched_at = {start["id"]: start["fetched_at"]}

    def ids_at(self, step: int) -> list[str]:
        """Return the papers first found in this step."""
        return [paper["id"] for paper in self.papers.values() if paper["step"] == step]

    def add(self, step: int, found: list[Found]) -> Stop | None:
        """Add the most cited new papers. Returns why the map must stop, if it must."""
        answers = [answer for group in found for answer in group.answers]
        # A paper already on the map keeps the record it was first shown with.
        shown = set(self.papers)
        for answer in answers:
            fetched_by_id = {paper["id"]: paper["fetched_at"] for paper in answer["papers"]}
            for paper_id, refs in answer["reference_ids"].items():
                if paper_id in shown:
                    continue
                self.references[paper_id] = refs
                self.reference_fetched_at[paper_id] = fetched_by_id[paper_id]
        ranked = _most_cited(paper for answer in answers for paper in answer["papers"])
        new = [paper for paper in ranked if paper["id"] not in self.papers]
        room = self.limit - len(self.papers)
        self.papers |= {paper["id"]: {**paper, "step": step} for paper in new[:room]}

        error = next((group.error for group in found if group.error), None)
        if error:
            return Stop("error", f"Step {step} is incomplete. {error}")
        if len(new) > room or any(group.has_more for group in found):
            return Stop("limit", f"Stopped in step {step} at the limit of {self.limit} papers.")
        return None

    def links(self) -> list[Link]:
        """Every citation between two papers on the map, also between papers of one step."""
        return [
            {
                "citing_id": citing,
                "cited_id": cited,
                "source": SOURCE,
                "record_id": citing,
                "fetched_at": self.reference_fetched_at[citing],
            }
            for citing in self.papers
            for cited in self.references[citing]
            if cited in self.papers
        ]

    def count_unavailable(self, direction: MapDirection, steps: int) -> int:
        """Count references that a finished map should show but OpenAlex did not return."""
        if direction == "cited_by":
            return 0
        followed = [paper["id"] for paper in self.papers.values() if paper["step"] < steps]
        listed = {cited for citing in followed for cited in self.references[citing]}
        return len(listed - self.papers.keys())


async def citation_map(
    openalex: OpenAlex,
    paper_id: str,
    direction: MapDirection = "both",
    steps: int = 1,
    limit: int = DEFAULT_PAPERS,
) -> CitationMap:
    """Follow citations from one paper, most cited papers first.

    Raises OpenAlexError when the starting paper cannot be loaded. A later failure stops
    the map, which then returns what it has found. Raises ValueError for a bad size.
    """
    _check_size(steps, limit)
    growing = GrowingMap(await openalex.paper(paper_id), limit)
    stop = None
    for step in range(1, steps + 1):
        found = await _follow(openalex, growing.ids_at(step - 1), direction, limit)
        stop = growing.add(step, found)
        if stop:
            break

    unavailable = None if stop else growing.count_unavailable(direction, steps)
    message = stop.message if stop else None
    if unavailable:
        message = f"OpenAlex lists {unavailable} more references but does not return them."
    return {
        "start_id": growing.start_id,
        "direction": direction,
        "steps": steps,
        "limit": limit,
        "complete": unavailable == 0,
        "stopped_by": stop.reason if stop else None,
        "message": message,
        "unavailable_references": unavailable,
        "papers": list(growing.papers.values()),
        "links": growing.links(),
    }


def _check_size(steps: int, limit: int) -> None:
    if not 1 <= steps <= MAX_STEPS:
        raise ValueError(f"steps must be 1 to {MAX_STEPS}, not {steps}.")
    if not MIN_PAPERS <= limit <= MAX_PAPERS:
        raise ValueError(f"limit must be {MIN_PAPERS} to {MAX_PAPERS}, not {limit}.")


async def _follow(
    openalex: OpenAlex, paper_ids: list[str], direction: MapDirection, limit: int
) -> list[Found]:
    """Fetch the neighbours of all these papers, in batches that run together."""
    directions: list[Direction] = ["cites", "cited_by"] if direction == "both" else [direction]
    return await asyncio.gather(
        *(
            _fetch(openalex, list(batch), one_way, limit)
            for one_way in directions
            for batch in batched(paper_ids, BATCH, strict=False)
        )
    )


async def _fetch(
    openalex: OpenAlex, paper_ids: list[str], direction: Direction, limit: int
) -> Found:
    """Fetch the `limit` most cited neighbours of one batch.

    That is always enough to fill the map, even if some of them are already on it.
    """
    answers: list[LinkedPapers] = []
    seen = 0
    while seen < limit:
        try:
            answer = await openalex.linked(paper_ids, direction, page=len(answers) + 1)
        except OpenAlexError as error:
            return Found(answers, error=error)
        answers.append(answer)
        seen += BATCH
        if seen >= answer["total"]:
            return Found(answers)
    return Found(answers, has_more=True)


def _most_cited(papers: Iterable[PaperSummary]) -> list[PaperSummary]:
    """Remove repeats and sort. The ID settles ties, so the order is always the same."""
    unique = {paper["id"]: paper for paper in papers}
    return sorted(
        unique.values(),
        key=lambda paper: (
            paper["cited_by_count"] is None,
            -(paper["cited_by_count"] or 0),
            paper["id"],
        ),
    )

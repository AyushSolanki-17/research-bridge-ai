import httpx
import pytest

from research_bridge_server.paper_search.citation_map import citation_map
from research_bridge_server.paper_search.openalex_client import OpenAlex, OpenAlexError


class MemoryCache:
    def __init__(self):
        self.data = {}

    async def get(self, key):
        return self.data.get(key)

    async def put(self, key, data):
        self.data[key] = data


class FakeOpenAlex:
    """Answers from a small set of papers, given as {number: numbers of the papers it cites}."""

    def __init__(self, references, hidden=(), failing=()):
        self.references = references
        self.hidden = hidden
        self.failing = failing
        self.requests = []

    def work(self, number):
        cited = [f"https://openalex.org/W{n}" for n in self.references[number]]
        name = f"https://openalex.org/W{number}"
        return {"id": name, "cited_by_count": number, "referenced_works": cited}

    def __call__(self, request):
        self.requests.append(request)
        if len(self.requests) in self.failing:
            return httpx.Response(429)
        if request.url.path != "/works":
            number = int(request.url.path.removeprefix("/works/W"))
            known = number in self.references
            return httpx.Response(200, json=self.work(number)) if known else httpx.Response(404)
        name, _, ids = request.url.params["filter"].partition(":")
        asked = {int(i[1:]) for i in ids.split("|")}
        if name == "cited_by":
            found = {cited for number in asked for cited in self.references[number]}
        else:
            found = {n for n, cited in self.references.items() if asked & set(cited)}
        ranked = sorted(found - set(self.hidden), reverse=True)
        size, page = int(request.url.params["per_page"]), int(request.url.params["page"])
        works = [self.work(n) for n in ranked[size * (page - 1) : size * page]]
        return httpx.Response(200, json={"meta": {"count": len(ranked)}, "results": works})


def reader(fake):
    transport = httpx.MockTransport(fake)
    return OpenAlex(httpx.AsyncClient(base_url="https://test", transport=transport), MemoryCache())


def steps_of(result):
    return {paper["id"]: paper["step"] for paper in result["papers"]}


def links_of(result):
    return {(link["citing_id"], link["cited_id"]) for link in result["links"]}


CHAIN = {1: [2, 3], 2: [3, 4], 3: [], 4: [5], 5: [], 9: [1]}


@pytest.mark.parametrize(
    ("direction", "steps", "expected"),
    [
        ("cites", 1, {"W1": 0, "W2": 1, "W3": 1}),
        ("cites", 3, {"W1": 0, "W2": 1, "W3": 1, "W4": 2, "W5": 3}),
        ("cited_by", 1, {"W1": 0, "W9": 1}),
        ("both", 1, {"W1": 0, "W2": 1, "W3": 1, "W9": 1}),
    ],
)
async def test_the_map_follows_the_chosen_direction_and_steps(direction, steps, expected):
    result = await citation_map(reader(FakeOpenAlex(CHAIN)), "W1", direction, steps)
    assert steps_of(result) == expected
    assert result["complete"]
    assert result["stopped_by"] is None


async def test_links_say_which_paper_cites_which_and_who_reported_it():
    result = await citation_map(reader(FakeOpenAlex(CHAIN)), "W1", "both", 1)
    fetched_by_id = {paper["id"]: paper["fetched_at"] for paper in result["papers"]}
    assert links_of(result) == {("W1", "W2"), ("W1", "W3"), ("W2", "W3"), ("W9", "W1")}
    for paper in result["papers"]:
        assert paper["source"] == "OpenAlex"
        assert paper["record_id"] == paper["id"]
        assert paper["fetched_at"]
    for link in result["links"]:
        assert link["source"] == "OpenAlex"
        assert link["record_id"] == link["citing_id"]
        assert link["fetched_at"] == fetched_by_id[link["citing_id"]]


async def test_each_step_is_fetched_in_batches():
    many = {1: list(range(2, 152))} | {n: [n + 1000] for n in range(2, 152)}
    many |= {n + 1000: [] for n in range(2, 152)}
    fake = FakeOpenAlex(many)
    result = await citation_map(reader(fake), "W1", "cites", 2, 200)
    # The paper, 2 pages for step 1, and one page for each of the 2 batches in step 2.
    assert len(fake.requests) == 5
    assert len(result["papers"]) == 200


async def test_the_limit_keeps_the_most_cited_papers_and_is_reported():
    fake = FakeOpenAlex({1: list(range(2, 152))} | {n: [] for n in range(2, 152)})
    result = await citation_map(reader(fake), "W1", "cites", 3, 4)
    assert list(steps_of(result)) == ["W1", "W151", "W150", "W149"]
    assert not result["complete"]
    assert result["stopped_by"] == "limit"
    assert result["message"] == "Stopped in step 1 at the limit of 4 papers."
    assert result["unavailable_references"] is None


async def test_a_map_that_fits_the_limit_exactly_is_complete():
    result = await citation_map(reader(FakeOpenAlex(CHAIN)), "W1", "cites", 3, 5)
    assert len(result["papers"]) == 5
    assert result["complete"]


async def test_a_later_failure_keeps_the_papers_already_found():
    fake = FakeOpenAlex(CHAIN, failing=[3])
    api = reader(fake)
    result = await citation_map(api, "W1", "cites", 3)
    assert steps_of(result) == {"W1": 0, "W2": 1, "W3": 1}
    assert not result["complete"]
    assert result["stopped_by"] == "error"
    assert result["message"].startswith("Step 2 is incomplete. OpenAlex is limiting requests.")

    # The failure is not saved, so trying again finishes the map.
    assert (await citation_map(api, "W1", "cites", 3))["complete"]


async def test_references_that_openalex_does_not_return_are_counted():
    result = await citation_map(reader(FakeOpenAlex(CHAIN, hidden=[3])), "W1", "cites", 1)
    assert result["unavailable_references"] == 1
    assert result["stopped_by"] is None
    assert not result["complete"]


async def test_papers_that_cite_each_other_do_not_loop():
    result = await citation_map(reader(FakeOpenAlex({1: [2], 2: [1]})), "W1", "both", 3)
    assert steps_of(result) == {"W1": 0, "W2": 1}
    assert links_of(result) == {("W1", "W2"), ("W2", "W1")}


async def test_an_unknown_starting_paper_is_an_error():
    with pytest.raises(OpenAlexError) as error:
        await citation_map(reader(FakeOpenAlex(CHAIN)), "W77")
    assert error.value.status == 404


@pytest.mark.parametrize(("steps", "limit"), [(0, 10), (4, 10), (1, 1), (1, 201)])
async def test_a_size_outside_the_limits_is_refused(steps, limit):
    with pytest.raises(ValueError, match="must be"):
        await citation_map(reader(FakeOpenAlex(CHAIN)), "W1", "cites", steps, limit)


async def test_a_paper_with_unknown_citations_ranks_after_zero_citations():
    class MissingCountOpenAlex(FakeOpenAlex):
        def work(self, number):
            work = super().work(number)
            work["cited_by_count"] = None if number == 2 else 0
            return work

    fake = MissingCountOpenAlex({1: [2, 3], 2: [], 3: []})
    result = await citation_map(reader(fake), "W1", "cites", 1, 2)
    assert list(steps_of(result)) == ["W1", "W3"]
    assert not result["complete"]
    assert result["stopped_by"] == "limit"


async def test_a_paper_met_again_keeps_the_record_that_its_links_came_from():
    api = reader(FakeOpenAlex({1: [2], 2: [1, 3], 3: []}))
    await api.paper("W1")  # Saved now, so later requests report a later time for W1.
    result = await citation_map(api, "W1", "both", 2)
    fetched_by_id = {paper["id"]: paper["fetched_at"] for paper in result["papers"]}
    for link in result["links"]:
        assert link["fetched_at"] == fetched_by_id[link["citing_id"]]


async def test_a_failed_page_keeps_the_pages_before_it():
    fake = FakeOpenAlex({1: list(range(2, 152))} | {n: [] for n in range(2, 152)}, failing=[3])
    result = await citation_map(reader(fake), "W1", "cites", 1, 200)
    assert len(result["papers"]) == 101
    assert result["stopped_by"] == "error"


async def test_neighbours_left_unfetched_are_reported_as_the_limit():
    # The paper cites itself, so the 100 fetched neighbours only just fill the map.
    many = {200: list(range(101, 201))} | {200: list(range(100, 201))}
    many |= {n: [] for n in range(100, 200)}
    result = await citation_map(reader(FakeOpenAlex(many)), "W200", "cites", 1, 100)
    assert len(result["papers"]) == 100
    assert result["stopped_by"] == "limit"


async def test_papers_cited_equally_often_are_ordered_by_id():
    class EqualCounts(FakeOpenAlex):
        def work(self, number):
            return super().work(number) | {"cited_by_count": 7}

    fake = EqualCounts({1: [2, 3, 4], 2: [], 3: [], 4: []})
    result = await citation_map(reader(fake), "W1", "cites", 1)
    assert list(steps_of(result)) == ["W1", "W2", "W3", "W4"]


@pytest.mark.parametrize("body", ["<html>Sign in to the network</html>", ""])
async def test_an_unreadable_answer_keeps_the_papers_already_found(body):
    fake = FakeOpenAlex(CHAIN)

    def garbled_after_step_one(request):
        answer = fake(request)
        return httpx.Response(200, text=body) if len(fake.requests) > 2 else answer

    result = await citation_map(reader(garbled_after_step_one), "W1", "cites", 3)
    assert steps_of(result) == {"W1": 0, "W2": 1, "W3": 1}
    assert result["stopped_by"] == "error"

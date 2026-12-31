import httpx
import pytest

from research_bridge_server.paper_search.openalex_client import OpenAlex, OpenAlexError


class MemoryCache:
    def __init__(self):
        self.data = {}

    async def get(self, key):
        return self.data.get(key)

    async def put(self, key, data):
        self.data[key] = data


def work(number, **extra):
    return {"id": f"https://openalex.org/W{number}", "display_name": f"Paper {number}"} | extra


def openalex(answer):
    """An OpenAlex client whose requests go to `answer`. Also returns the list of requests."""
    requests = []

    def handle(request):
        requests.append(request)
        return answer(request)

    client = httpx.AsyncClient(base_url="https://test", transport=httpx.MockTransport(handle))
    return OpenAlex(client, MemoryCache()), requests


async def test_missing_values_stay_unknown():
    api, _ = openalex(lambda r: httpx.Response(200, json=work(1)))
    paper = await api.paper("W1")
    assert paper["cited_by_count"] is None
    assert paper["abstract"] is None


async def test_abstract_words_are_put_back_in_order():
    index = {"papers": [1, 3], "Good": [0], "cite": [2]}
    api, _ = openalex(lambda r: httpx.Response(200, json=work(1, abstract_inverted_index=index)))
    assert (await api.paper("W1"))["abstract"] == "Good papers cite papers"


async def test_references_are_batched_saved_and_missing_ones_counted():
    ids = [f"https://openalex.org/W{n}" for n in range(2, 252)]

    def answer(request):
        if request.url.path == "/works/W1":
            return httpx.Response(200, json=work(1, referenced_works=ids))
        wanted = request.url.params["filter"].removeprefix("openalex:").split("|")
        found = [work(i[1:], cited_by_count=int(i[1:])) for i in wanted if i != "W2"]
        return httpx.Response(200, json={"results": found})

    api, requests = openalex(answer)
    result = await api.references("W1")
    assert result["total"] == 250
    assert len(result["papers"]) == 249
    assert result["papers"][0]["id"] == "W251"
    assert len(requests) == 4  # The paper itself, then 250 references in 3 batches.

    await api.references("W1")
    assert len(requests) == 4  # The second time, everything comes from the cache.


@pytest.mark.parametrize(
    "text", ["10.7717/PeerJ.4375", "https://doi.org/10.7717/peerj.4375", "doi:10.7717/peerj.4375"]
)
async def test_doi_opens_the_exact_paper(text):
    api, requests = openalex(lambda r: httpx.Response(200, json=work(1)))
    assert (await api.search(text))["papers"][0]["id"] == "W1"
    assert requests[0].url.path.lower() == "/works/doi:10.7717/peerj.4375"


async def test_repeated_search_uses_the_saved_answer():
    page = {"meta": {"count": 1}, "results": [work(1)]}
    api, requests = openalex(lambda r: httpx.Response(200, json=page))
    assert await api.search("Graph  Networks") == await api.search("graph networks")
    assert len(requests) == 1


@pytest.mark.parametrize(
    ("status", "shown", "tries"), [(404, 404, 1), (429, 429, 1), (500, 502, 2)]
)
async def test_errors_are_reported_and_only_server_errors_retried(status, shown, tries):
    api, requests = openalex(lambda r: httpx.Response(status))
    with pytest.raises(OpenAlexError) as error:
        await api.paper("W1")
    assert error.value.status == shown
    assert len(requests) == tries


async def test_search_drops_symbols_openalex_rejects():
    page = {"meta": {"count": 1}, "results": [work(1)]}
    api, requests = openalex(lambda r: httpx.Response(200, json=page))
    await api.search("deep | networks?")
    assert requests[0].url.params["search"] == "deep networks"
    assert await api.search("??") == {"total": 0, "papers": []}


async def test_every_paper_carries_its_source_record_id_and_fetch_time():
    def answer(request):
        if request.url.path == "/works/W1":
            return httpx.Response(200, json=work(1, referenced_works=["https://openalex.org/W2"]))
        if request.url.params.get("filter") == "openalex:W2":
            return httpx.Response(200, json={"results": [work(2)]})
        return httpx.Response(200, json={"meta": {"count": 1}, "results": [work(3)]})

    api, _ = openalex(answer)
    for paper in (
        await api.paper("W1"),
        (await api.search("topic"))["papers"][0],
        (await api.references("W1"))["papers"][0],
        (await api.citations("W1"))["papers"][0],
    ):
        assert paper["source"] == "OpenAlex"
        assert paper["record_id"] == paper["id"]
        assert paper["fetched_at"]

    first = await api.search("topic")
    second = await api.search("topic")
    assert first["papers"][0]["fetched_at"] == second["papers"][0]["fetched_at"]


async def test_old_cached_answers_without_source_details_are_refetched():
    old_paper = {"id": "W1", "title": "Old", "source_url": "https://openalex.org/W1"}
    cache = MemoryCache()
    cache.data["paper:W1"] = old_paper
    cache.data["search:topic"] = {"total": 1, "papers": [old_paper]}

    def answer(request):
        if request.url.path == "/works/W1":
            return httpx.Response(200, json=work(1))
        return httpx.Response(200, json={"meta": {"count": 1}, "results": [work(1)]})

    client = httpx.AsyncClient(base_url="https://test", transport=httpx.MockTransport(answer))
    api = OpenAlex(client, cache)

    paper = await api.paper("W1")
    listed = (await api.search("topic"))["papers"][0]
    for item in (paper, listed):
        assert item["source"] == "OpenAlex"
        assert item["record_id"] == "W1"
        assert item["fetched_at"]


async def test_saved_reference_and_link_lists_without_source_details_are_refetched():
    old = {"total": 1, "papers": [{"id": "W2", "title": "Old"}]}
    page = {"meta": {"count": 1}, "results": [work(2)]}

    def answer(request):
        if request.url.path == "/works/W1":
            return httpx.Response(200, json=work(1, referenced_works=["https://openalex.org/W2"]))
        return httpx.Response(200, json=page)

    api, _ = openalex(answer)
    api.cache.data["references:W1"] = old
    api.cache.data["linked:cites:W1:1"] = old | {"reference_ids": {"W2": []}}
    for listed in (await api.references("W1"), await api.linked(["W1"], "cites", 1)):
        assert listed["papers"][0]["source"] == "OpenAlex"
        assert listed["papers"][0]["fetched_at"]


async def test_a_saved_paper_keeps_its_first_fetch_time():
    api, requests = openalex(lambda r: httpx.Response(200, json=work(1)))
    first = await api.paper("W1")
    assert (await api.paper("W1"))["fetched_at"] == first["fetched_at"]
    assert len(requests) == 1

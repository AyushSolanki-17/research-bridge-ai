import httpx
import pytest

from research_bridge_server.paper_search.openalex_client import OpenAlex
from research_bridge_server.paper_search.router import get_openalex

RESEARCH_PROJECT = {
    "name": "Trace Project",
    "short_name": "TRC",
    "goal": "Link research records and tickets.",
    "kind": "both",
}

SECOND_PROJECT = {
    "name": "Other Project",
    "short_name": "OTH",
    "goal": "Separate project.",
    "kind": "both",
}

ENGINEERING_PROJECT = {
    "name": "Eng Project",
    "short_name": "ENG",
    "goal": "Engineering only.",
    "kind": "engineering",
}


class MemoryCache:
    async def get(self, key: str):
        return None

    async def put(self, key: str, data: object) -> None:
        return None


def make_paper_client():
    def handle(request):
        return httpx.Response(
            200,
            json={"id": "https://openalex.org/W10", "display_name": "Trace Paper"},
        )

    return OpenAlex(
        httpx.AsyncClient(base_url="https://test", transport=httpx.MockTransport(handle)),
        MemoryCache(),
    )


@pytest.fixture
def project(client) -> dict:
    return client.post("/api/projects", json=RESEARCH_PROJECT).json()


@pytest.fixture
def other_project(client) -> dict:
    return client.post("/api/projects", json=SECOND_PROJECT).json()


@pytest.fixture
def engineering_project(client) -> dict:
    return client.post("/api/projects", json=ENGINEERING_PROJECT).json()


@pytest.fixture
def use_fake_papers(app):
    app.dependency_overrides[get_openalex] = make_paper_client


def make_records(client, project, doi="10.1000/trace"):
    q = client.post(f"/api/projects/{project['id']}/questions", json={"text": "RQ1"}).json()
    h = client.post(
        f"/api/projects/{project['id']}/hypotheses",
        json={"question_id": q["id"], "text": "H1"},
    ).json()
    d = client.post(
        f"/api/projects/{project['id']}/decisions",
        json={"text": "D1", "reason": "Strong pilot result.", "question_id": q["id"]},
    ).json()
    p = client.post(f"/api/projects/{project['id']}/papers", json={"doi": doi}).json()
    t = client.post(
        f"/api/projects/{project['id']}/tickets",
        json={"title": "Build script", "description": "", "side": "research"},
    ).json()
    return {"question": q, "hypothesis": h, "decision": d, "paper": p, "ticket": t}


def test_allowed_pairs_are_stored_once_and_returned_from_both_sides(
    client, project, use_fake_papers
):
    recs = make_records(client, project)
    pairs = [
        ("question", "hypothesis"),
        ("question", "decision"),
        ("question", "paper"),
        ("question", "ticket"),
        ("hypothesis", "decision"),
        ("hypothesis", "paper"),
        ("hypothesis", "ticket"),
        ("paper", "decision"),
        ("paper", "ticket"),
        ("decision", "ticket"),
    ]
    for from_kind, to_kind in pairs:
        response = client.post(
            f"/api/projects/{project['id']}/links",
            json={
                "from_kind": from_kind,
                "from_id": recs[from_kind]["id"],
                "to_kind": to_kind,
                "to_id": recs[to_kind]["id"],
                "meaning": "relates",
            },
        )
        assert response.status_code == 201
        link = response.json()

        from_groups = client.get(f"/api/{from_kind}/{recs[from_kind]['id']}/links").json()["groups"]
        to_groups = client.get(f"/api/{to_kind}/{recs[to_kind]['id']}/links").json()["groups"]
        assert any(
            item["link_id"] == link["id"] and item["direction"] == "out"
            for group in from_groups
            if group["kind"] == to_kind
            for item in group["items"]
        )
        assert any(
            item["link_id"] == link["id"] and item["direction"] == "in"
            for group in to_groups
            if group["kind"] == from_kind
            for item in group["items"]
        )


def test_refused_pair_and_cross_project_link_return_409(
    client, project, other_project, use_fake_papers
):
    recs = make_records(client, project, doi="10.1000/one")
    other_recs = make_records(client, other_project, doi="10.1000/two")

    refused = client.post(
        f"/api/projects/{project['id']}/links",
        json={
            "from_kind": "ticket",
            "from_id": recs["ticket"]["id"],
            "to_kind": "question",
            "to_id": recs["question"]["id"],
        },
    )
    assert refused.status_code == 409

    cross = client.post(
        f"/api/projects/{project['id']}/links",
        json={
            "from_kind": "question",
            "from_id": recs["question"]["id"],
            "to_kind": "ticket",
            "to_id": other_recs["ticket"]["id"],
        },
    )
    assert cross.status_code == 409


def test_trace_reports_recorded_and_not_recorded_steps(client, project, use_fake_papers):
    recs = make_records(client, project)
    client.post(
        f"/api/projects/{project['id']}/links",
        json={
            "from_kind": "question",
            "from_id": recs["question"]["id"],
            "to_kind": "paper",
            "to_id": recs["paper"]["id"],
        },
    )
    client.post(
        f"/api/projects/{project['id']}/links",
        json={
            "from_kind": "paper",
            "from_id": recs["paper"]["id"],
            "to_kind": "decision",
            "to_id": recs["decision"]["id"],
        },
    )

    trace = client.get(f"/api/question/{recs['question']['id']}/trace")
    assert trace.status_code == 200
    by_step = {step["step"]: step for step in trace.json()["steps"]}
    assert by_step["question"]["status"] == "recorded"
    assert by_step["paper"]["status"] == "recorded"
    assert by_step["decision"]["status"] == "recorded"
    assert by_step["evidence"]["status"] == "not recorded"
    assert by_step["experiment"]["status"] == "not recorded"
    assert by_step["claim"]["status"] == "not recorded"
    assert by_step["section"]["status"] == "not recorded"


def test_tickets_without_reason_respects_own_text_links_and_engineering_projects(
    client, project, engineering_project, use_fake_papers
):
    recs = make_records(client, project)
    with_text = client.post(
        f"/api/projects/{project['id']}/tickets",
        json={
            "title": "Has text",
            "description": "",
            "side": "research",
            "reason": "Needed for pilot.",
        },
    ).json()

    without = client.get(f"/api/projects/{project['id']}/tickets-without-reason").json()
    assert [item["id"] for item in without] == [recs["ticket"]["id"]]
    assert with_text["id"] not in [item["id"] for item in without]

    client.post(
        f"/api/projects/{project['id']}/links",
        json={
            "from_kind": "question",
            "from_id": recs["question"]["id"],
            "to_kind": "ticket",
            "to_id": recs["ticket"]["id"],
        },
    )
    assert client.get(f"/api/projects/{project['id']}/tickets-without-reason").json() == []

    # Engineering project returns empty list and refuses research links
    client.post(
        f"/api/projects/{engineering_project['id']}/tickets",
        json={"title": "Eng task", "description": "", "side": "engineering"},
    )
    assert (
        client.get(f"/api/projects/{engineering_project['id']}/tickets-without-reason").json() == []
    )
    assert (
        client.post(
            f"/api/projects/{engineering_project['id']}/links",
            json={
                "from_kind": "question",
                "from_id": recs["question"]["id"],
                "to_kind": "ticket",
                "to_id": recs["ticket"]["id"],
            },
        ).status_code
        == 409
    )


def test_linked_paper_cannot_be_deleted_before_its_links(client, project, use_fake_papers):
    recs = make_records(client, project)
    link = client.post(
        f"/api/projects/{project['id']}/links",
        json={
            "from_kind": "question",
            "from_id": recs["question"]["id"],
            "to_kind": "paper",
            "to_id": recs["paper"]["id"],
        },
    ).json()

    assert client.delete(f"/api/project-papers/{recs['paper']['id']}").status_code == 409
    assert client.delete(f"/api/links/{link['id']}").status_code == 204
    assert client.delete(f"/api/project-papers/{recs['paper']['id']}").status_code == 204


def test_another_organization_sees_and_changes_nothing(client, stranger, project, use_fake_papers):
    recs = make_records(client, project)
    link = client.post(
        f"/api/projects/{project['id']}/links",
        json={
            "from_kind": "question",
            "from_id": recs["question"]["id"],
            "to_kind": "paper",
            "to_id": recs["paper"]["id"],
        },
    ).json()

    assert stranger.get(f"/api/question/{recs['question']['id']}/links").status_code == 404
    assert stranger.get(f"/api/question/{recs['question']['id']}/trace").status_code == 404
    assert stranger.get(f"/api/projects/{project['id']}/tickets-without-reason").status_code == 404
    assert stranger.delete(f"/api/links/{link['id']}").status_code == 404
    assert (
        stranger.post(
            f"/api/projects/{project['id']}/links",
            json={
                "from_kind": "question",
                "from_id": recs["question"]["id"],
                "to_kind": "ticket",
                "to_id": recs["ticket"]["id"],
            },
        ).status_code
        == 404
    )

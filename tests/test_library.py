import httpx
import pytest

from research_bridge_server.paper_search.openalex_client import OpenAlex, OpenAlexError
from research_bridge_server.paper_search.router import get_openalex

RESEARCH_PROJECT = {
    "name": "Reading List",
    "short_name": "READ",
    "goal": "Collect papers by DOI.",
    "kind": "research",
}

ENGINEERING_PROJECT = {
    "name": "App Build",
    "short_name": "APP",
    "goal": "Engineering only.",
    "kind": "engineering",
}


class MemoryCache:
    def __init__(self) -> None:
        self.data: dict[str, object] = {}

    async def get(self, key: str):
        return self.data.get(key)

    async def put(self, key: str, data: object) -> None:
        self.data[key] = data


def fake_openalex(answer):
    client = httpx.AsyncClient(base_url="https://test", transport=httpx.MockTransport(answer))
    return OpenAlex(client, MemoryCache())


def openalex_work(**extra):
    return {
        "id": "https://openalex.org/W42",
        "display_name": "A Useful Paper",
        "publication_year": 2025,
        "authorships": [{"author": {"display_name": "Ada Lovelace"}}],
        "primary_location": {"source": {"display_name": "Journal of Tests"}, "license": "cc-by"},
        **extra,
    }


@pytest.fixture
def project(client) -> dict:
    return client.post("/api/projects", json=RESEARCH_PROJECT).json()


@pytest.fixture
def engineering_project(client) -> dict:
    return client.post("/api/projects", json=ENGINEERING_PROJECT).json()


@pytest.fixture
def use_openalex(app):
    def install(handler):
        app.dependency_overrides[get_openalex] = lambda: fake_openalex(handler)

    return install


def test_adding_a_paper_by_doi_saves_facts_and_links_to_a_question(client, project, use_openalex):
    use_openalex(lambda r: httpx.Response(200, json=openalex_work()))
    question = client.post(f"/api/projects/{project['id']}/questions", json={"text": "Q1"}).json()

    created = client.post(
        f"/api/projects/{project['id']}/papers",
        json={"doi": "https://doi.org/10.1000/XYZ123"},
    )
    assert created.status_code == 201
    paper = created.json()
    assert paper["title"] == "A Useful Paper"
    assert paper["authors"] == ["Ada Lovelace"]
    assert paper["year"] == 2025
    assert paper["venue"] == "Journal of Tests"
    assert paper["doi"] == "10.1000/xyz123"
    assert paper["licence"] == "cc-by"
    assert paper["source"] == "OpenAlex"
    assert paper["record_id"] == "W42"
    assert paper["question_id"] is None
    assert paper["note_count"] == 0
    assert paper["version"] == 1

    linked = client.patch(
        f"/api/project-papers/{paper['id']}",
        json={"question_id": question["id"], "version": 1},
    )
    assert linked.status_code == 200
    assert linked.json()["question_id"] == question["id"]
    assert linked.json()["version"] == 2
    assert client.get(f"/api/project-papers/{paper['id']}").json() == linked.json()


def test_missing_values_and_unknown_licence_stay_null(client, project, use_openalex):
    use_openalex(
        lambda r: httpx.Response(
            200,
            json={"id": "https://openalex.org/W99"},
        )
    )
    created = client.post(
        f"/api/projects/{project['id']}/papers",
        json={"doi": "10.1000/unknown"},
    )
    assert created.status_code == 201
    paper = created.json()
    assert paper["title"] is None
    assert paper["authors"] == []
    assert paper["year"] is None
    assert paper["venue"] is None
    assert paper["licence"] is None


@pytest.mark.parametrize(("status", "expected"), [(404, 404), (429, 429), (500, 502)])
def test_openalex_failures_save_nothing(client, project, use_openalex, status, expected):
    use_openalex(lambda r: httpx.Response(status))

    response = client.post(
        f"/api/projects/{project['id']}/papers",
        json={"doi": "10.1000/missing"},
    )
    assert response.status_code == expected
    assert client.get(f"/api/projects/{project['id']}/papers").json() == []


def test_openalex_network_error_returns_502_and_saves_nothing(app, client, project):
    class BrokenOpenAlex:
        async def paper(self, paper_id: str):
            raise OpenAlexError(502, "OpenAlex did not answer. Try again.")

    app.dependency_overrides[get_openalex] = lambda: BrokenOpenAlex()
    response = client.post(
        f"/api/projects/{project['id']}/papers",
        json={"doi": "10.1000/down"},
    )
    assert response.status_code == 502
    assert client.get(f"/api/projects/{project['id']}/papers").json() == []


def test_adding_the_same_paper_twice_returns_409(client, project, use_openalex):
    use_openalex(lambda r: httpx.Response(200, json=openalex_work()))

    first = client.post(f"/api/projects/{project['id']}/papers", json={"doi": "10.1000/dup"})
    assert first.status_code == 201

    second = client.post(
        f"/api/projects/{project['id']}/papers",
        json={"doi": "doi:10.1000/DUP"},
    )
    assert second.status_code == 409


def test_notes_are_managed_separately_and_block_delete_unless_confirmed(
    client, project, use_openalex, clock
):
    use_openalex(lambda r: httpx.Response(200, json=openalex_work()))
    paper = client.post(
        f"/api/projects/{project['id']}/papers",
        json={"doi": "10.1000/notes"},
    ).json()

    first = client.post(
        f"/api/project-papers/{paper['id']}/notes",
        json={"text": "Key finding on method.", "page": "4"},
    ).json()
    clock.pass_days(1)
    second = client.post(
        f"/api/project-papers/{paper['id']}/notes",
        json={"text": "Check equation 2."},
    ).json()

    assert [n["id"] for n in client.get(f"/api/project-papers/{paper['id']}/notes").json()] == [
        second["id"],
        first["id"],
    ]
    assert client.get(f"/api/project-papers/{paper['id']}").json()["note_count"] == 2

    edited = client.patch(
        f"/api/notes/{first['id']}",
        json={"text": "Updated finding.", "page": "5", "version": 1},
    )
    assert edited.status_code == 200
    assert edited.json()["text"] == "Updated finding."
    assert edited.json()["version"] == 2
    assert (
        client.patch(f"/api/notes/{first['id']}", json={"text": "Stale", "version": 1}).status_code
        == 409
    )

    blocked = client.delete(f"/api/project-papers/{paper['id']}")
    assert blocked.status_code == 409
    assert "2" in blocked.json()["detail"]

    assert client.delete(f"/api/notes/{second['id']}").status_code == 204
    assert client.get(f"/api/project-papers/{paper['id']}").json()["note_count"] == 1

    deleted = client.delete(f"/api/project-papers/{paper['id']}?with_notes=true")
    assert deleted.status_code == 204
    assert client.get(f"/api/project-papers/{paper['id']}").status_code == 404


def test_engineering_project_refuses_new_papers(client, engineering_project, use_openalex):
    use_openalex(lambda r: httpx.Response(200, json=openalex_work()))
    response = client.post(
        f"/api/projects/{engineering_project['id']}/papers",
        json={"doi": "10.1000/eng"},
    )
    assert response.status_code == 409


def test_another_organization_sees_and_changes_nothing(client, stranger, project, use_openalex):
    use_openalex(lambda r: httpx.Response(200, json=openalex_work()))
    paper = client.post(
        f"/api/projects/{project['id']}/papers",
        json={"doi": "10.1000/org"},
    ).json()
    note = client.post(
        f"/api/project-papers/{paper['id']}/notes",
        json={"text": "Private note."},
    ).json()

    assert stranger.get(f"/api/projects/{project['id']}/papers").status_code == 404
    assert (
        stranger.post(
            f"/api/projects/{project['id']}/papers", json={"doi": "10.1000/x"}
        ).status_code
        == 404
    )
    assert stranger.get(f"/api/project-papers/{paper['id']}").status_code == 404
    assert (
        stranger.patch(
            f"/api/project-papers/{paper['id']}",
            json={"question_id": None, "version": 1},
        ).status_code
        == 404
    )
    assert stranger.delete(f"/api/project-papers/{paper['id']}?with_notes=true").status_code == 404
    assert stranger.get(f"/api/project-papers/{paper['id']}/notes").status_code == 404
    assert (
        stranger.post(f"/api/project-papers/{paper['id']}/notes", json={"text": "No"}).status_code
        == 404
    )
    assert (
        stranger.patch(f"/api/notes/{note['id']}", json={"text": "No", "version": 1}).status_code
        == 404
    )
    assert stranger.delete(f"/api/notes/{note['id']}").status_code == 404

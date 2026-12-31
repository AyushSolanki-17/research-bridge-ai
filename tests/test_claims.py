import httpx
import pytest
from sqlalchemy import text

from research_bridge_server.claims.dependencies import get_result_provider
from research_bridge_server.claims.models import RunResult
from research_bridge_server.paper_search.openalex_client import OpenAlex
from research_bridge_server.paper_search.router import get_openalex

RESEARCH_PROJECT = {
    "name": "Claims Project",
    "short_name": "CLM",
    "goal": "Track claims and proof.",
    "kind": "both",
}

ENGINEERING_PROJECT = {
    "name": "App Project",
    "short_name": "APP",
    "goal": "Engineering only.",
    "kind": "engineering",
}


class MemoryCache:
    async def get(self, key: str):
        return None

    async def put(self, key: str, data: object) -> None:
        return None


class FakeResultProvider:
    def __init__(self) -> None:
        self.results: dict[str, RunResult] = {}

    def current(self, organization_id, project_ids, target_ids) -> dict[str, RunResult]:
        return {key: self.results[key] for key in target_ids if key in self.results}


def make_paper_client():
    def handle(request):
        return httpx.Response(
            200,
            json={"id": "https://openalex.org/W55", "display_name": "Evidence Paper"},
        )

    return OpenAlex(
        httpx.AsyncClient(base_url="https://test", transport=httpx.MockTransport(handle)),
        MemoryCache(),
    )


@pytest.fixture
def project(client) -> dict:
    return client.post("/api/projects", json=RESEARCH_PROJECT).json()


@pytest.fixture
def engineering_project(client) -> dict:
    return client.post("/api/projects", json=ENGINEERING_PROJECT).json()


@pytest.fixture
def fake_results(app) -> FakeResultProvider:
    provider = FakeResultProvider()
    app.dependency_overrides[get_result_provider] = lambda: provider
    return provider


@pytest.fixture
def use_fake_papers(app):
    app.dependency_overrides[get_openalex] = make_paper_client


def test_claim_starts_flagged_no_proof_and_flags_cannot_be_set_by_hand(client, project):
    created = client.post(
        f"/api/projects/{project['id']}/claims",
        json={"text": "Method A beats baseline by 10%."},
    )
    assert created.status_code == 201
    claim = created.json()
    assert claim["state"] == "draft"
    assert claim["flags"] == ["no_proof"]
    assert claim["proofs"] == []

    refused = client.patch(
        f"/api/claims/{claim['id']}",
        json={"flags": [], "version": 1},
    )
    assert refused.status_code == 422


def test_paper_proof_word_limit_retraction_and_delete_protection(
    app, client, project, use_fake_papers
):
    paper = client.post(f"/api/projects/{project['id']}/papers", json={"doi": "10.1000/ev"}).json()
    claim = client.post(f"/api/projects/{project['id']}/claims", json={"text": "Claim 1"}).json()

    too_long = " ".join(["word"] * 76)
    assert (
        client.post(
            f"/api/claims/{claim['id']}/proofs",
            json={
                "kind": "paper",
                "target_id": paper["id"],
                "meaning": "supports",
                "page": "3",
                "quote": too_long,
            },
        ).status_code
        == 422
    )

    proof = client.post(
        f"/api/claims/{claim['id']}/proofs",
        json={
            "kind": "paper",
            "target_id": paper["id"],
            "meaning": "speaks_against",
            "page": "3",
            "quote": "We observed no statistically significant gain.",
        },
    )
    assert proof.status_code == 201

    shown = client.get(f"/api/claims/{claim['id']}").json()
    assert shown["flags"] == ["speaks_against"]

    # Paper used as proof cannot be deleted
    assert client.delete(f"/api/project-papers/{paper['id']}").status_code == 409

    # Mark paper retracted -> flag appears
    with app.state.engine.connect() as connection:
        connection.execute(
            text("UPDATE project_papers SET retracted = true WHERE id = :id"),
            {"id": paper["id"]},
        )
        connection.commit()

    retracted = client.get(f"/api/claims/{claim['id']}").json()
    assert "paper_retracted" in retracted["flags"]
    assert "speaks_against" in retracted["flags"]

    # Deleting proof allows deleting the paper
    assert client.delete(f"/api/proofs/{proof.json()['id']}").status_code == 204
    assert client.delete(f"/api/project-papers/{paper['id']}").status_code == 204


def test_run_proof_flags_changed_value_and_check_clears_it(client, project, fake_results):
    fake_results.results["run-1"] = RunResult(
        value="0.82",
        source="run-1/metrics.json",
        code_committed=False,
        run_count=1,
        reported_by_agent=True,
        results_file_attached=True,
    )
    claim = client.post(
        f"/api/projects/{project['id']}/claims",
        json={"text": "F1 is 0.82."},
    ).json()
    proof = client.post(
        f"/api/claims/{claim['id']}/proofs",
        json={"kind": "run", "target_id": "run-1", "meaning": "supports"},
    ).json()

    shown = client.get(f"/api/claims/{claim['id']}").json()
    assert "code_not_committed" in shown["flags"]
    assert "only_one_run" in shown["flags"]
    assert "reported_by_agent" in shown["flags"]
    assert "result_changed" not in shown["flags"]

    # Change run value -> result_changed flag appears, claim text untouched
    fake_results.results["run-1"] = RunResult(
        value="0.79",
        source="run-1/metrics.json",
        code_committed=True,
        run_count=3,
        reported_by_agent=False,
        results_file_attached=True,
    )
    changed = client.get(f"/api/claims/{claim['id']}").json()
    assert "result_changed" in changed["flags"]
    assert changed["text"] == "F1 is 0.82."
    assert changed["proofs"][0]["value_when_linked"] == "0.82"
    assert changed["proofs"][0]["value_now"] == "0.79"

    # Calling check updates value_when_linked and clears result_changed
    checked = client.post(f"/api/proofs/{proof['id']}/check")
    assert checked.status_code == 200
    after = client.get(f"/api/claims/{claim['id']}").json()
    assert after["flags"] == []


def test_agent_reported_number_without_results_file_cannot_support_claim(
    client, project, fake_results
):
    fake_results.results["run-agent"] = RunResult(
        value="0.99",
        source="chat",
        reported_by_agent=True,
        results_file_attached=False,
    )
    claim = client.post(f"/api/projects/{project['id']}/claims", json={"text": "C"}).json()
    refused = client.post(
        f"/api/claims/{claim['id']}/proofs",
        json={"kind": "run", "target_id": "run-agent", "meaning": "supports"},
    )
    assert refused.status_code == 409
    assert "results file" in refused.json()["detail"].lower()


def test_claim_trace_reports_broken_steps(client, project):
    claim = client.post(f"/api/projects/{project['id']}/claims", json={"text": "Alone"}).json()
    trace = client.get(f"/api/claims/{claim['id']}/trace")
    assert trace.status_code == 200
    by_step = {step["step"]: step for step in trace.json()["steps"]}
    assert by_step["claim"]["status"] == "recorded"
    assert by_step["question"]["status"] == "not recorded"
    assert by_step["run"]["status"] == "not recorded"


def test_another_organization_sees_and_changes_nothing(client, stranger, project):
    claim = client.post(f"/api/projects/{project['id']}/claims", json={"text": "Private"}).json()
    assert stranger.get(f"/api/projects/{project['id']}/claims").status_code == 404
    assert (
        stranger.post(f"/api/projects/{project['id']}/claims", json={"text": "No"}).status_code
        == 404
    )
    assert stranger.get(f"/api/claims/{claim['id']}").status_code == 404
    assert (
        stranger.patch(f"/api/claims/{claim['id']}", json={"text": "No", "version": 1}).status_code
        == 404
    )
    assert stranger.get(f"/api/claims/{claim['id']}/trace").status_code == 404

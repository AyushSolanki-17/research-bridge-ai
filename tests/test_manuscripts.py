import logging

import pytest

from research_bridge_server.claims.dependencies import get_result_provider
from research_bridge_server.claims.models import RunResult

RESEARCH_PROJECT = {
    "name": "Paper Project",
    "short_name": "PPR",
    "goal": "Prepare a paper for submission.",
    "kind": "both",
}

ENGINEERING_PROJECT = {
    "name": "App Project",
    "short_name": "APP",
    "goal": "Engineering only.",
    "kind": "engineering",
}


class FakeResults:
    def current(self, organization_id, project_ids, target_ids) -> dict[str, RunResult]:
        result = RunResult(value="0.9", source="m.json", run_count=1)
        return {"run-1": result} if "run-1" in target_ids else {}


@pytest.fixture
def project(client) -> dict:
    return client.post("/api/projects", json=RESEARCH_PROJECT).json()


@pytest.fixture
def engineering_project(client) -> dict:
    return client.post("/api/projects", json=ENGINEERING_PROJECT).json()


def test_manuscript_tracks_deadline_on_home_page_and_never_logs_author_names(
    client, project, caplog
):
    with caplog.at_level(logging.INFO):
        created = client.post(
            f"/api/projects/{project['id']}/manuscripts",
            json={
                "title": "Main Paper",
                "venue": "NeurIPS",
                "deadline": "2026-12-25",
            },
        )
        assert created.status_code == 201
        ms = created.json()
        assert ms["state"] == "writing"
        assert ms["deadline"] == "2026-12-25"

        with_author = client.post(
            f"/api/manuscripts/{ms['id']}/authors",
            json={"name": "Grace Hopper", "order": 1, "role": "lead"},
        )
        assert with_author.status_code == 201
        assert with_author.json()["authors"][0]["name"] == "Grace Hopper"

    assert "Grace Hopper" not in caplog.text

    # Deadline appears as a project milestone on the home page
    home = client.get("/api/home").json()
    assert any(
        item["project"]["id"] == project["id"] and item["date"] == "2026-12-25"
        for item in home["due"]
    )


def test_claim_in_two_sections_and_to_check_counts_in_order(app, client, project):
    app.dependency_overrides[get_result_provider] = FakeResults
    claim_no_proof = client.post(
        f"/api/projects/{project['id']}/claims",
        json={"text": "Unproven claim"},
    ).json()
    claim_one_run = client.post(
        f"/api/projects/{project['id']}/claims",
        json={"text": "One-run claim"},
    ).json()
    client.post(
        f"/api/claims/{claim_one_run['id']}/proofs",
        json={"kind": "run", "target_id": "run-1", "meaning": "supports"},
    )

    ms = client.post(
        f"/api/projects/{project['id']}/manuscripts",
        json={"title": "Check Paper"},
    ).json()
    # Place claim_one_run in two sections; leave claim_no_proof in none
    client.post(
        f"/api/manuscripts/{ms['id']}/sections",
        json={"name": "Results", "order": 1, "state": "draft", "claims": [claim_one_run["id"]]},
    )
    updated = client.post(
        f"/api/manuscripts/{ms['id']}/sections",
        json={
            "name": "Discussion",
            "order": 2,
            "state": "not_started",
            "claims": [claim_one_run["id"]],
        },
    ).json()

    assert [item["reason"] for item in updated["to_check"]] == [
        "flagged_claims",
        "claims_without_proof",
        "claims_in_no_section",
        "claims_on_one_run",
    ]
    counts = {item["reason"]: item["count"] for item in updated["to_check"]}
    assert counts == {
        "flagged_claims": 2,
        "claims_without_proof": 1,
        "claims_in_no_section": 1,
        "claims_on_one_run": 1,
    }
    assert claim_one_run["id"] in updated["sections"][0]["claims"]
    assert claim_one_run["id"] in updated["sections"][1]["claims"]
    assert claim_no_proof["id"] not in updated["sections"][0]["claims"]


def test_another_organization_sees_and_changes_nothing(client, stranger, project):
    ms = client.post(
        f"/api/projects/{project['id']}/manuscripts",
        json={"title": "Private Paper"},
    ).json()
    assert stranger.get(f"/api/projects/{project['id']}/manuscripts").status_code == 404
    assert (
        stranger.post(
            f"/api/projects/{project['id']}/manuscripts", json={"title": "No"}
        ).status_code
        == 404
    )
    assert stranger.get(f"/api/manuscripts/{ms['id']}").status_code == 404
    assert (
        stranger.patch(
            f"/api/manuscripts/{ms['id']}",
            json={"title": "No", "version": 1},
        ).status_code
        == 404
    )
    assert (
        stranger.post(
            f"/api/manuscripts/{ms['id']}/sections",
            json={"name": "No"},
        ).status_code
        == 404
    )
    assert (
        stranger.post(
            f"/api/manuscripts/{ms['id']}/authors",
            json={"name": "No"},
        ).status_code
        == 404
    )

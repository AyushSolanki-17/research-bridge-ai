import pytest
from sqlalchemy import text

RESEARCH_PROJECT = {
    "name": "Eval Project",
    "short_name": "EVL",
    "goal": "Run simple experiments.",
    "kind": "both",
}

ENGINEERING_PROJECT = {
    "name": "App Project",
    "short_name": "APP",
    "goal": "Engineering only.",
    "kind": "engineering",
}


@pytest.fixture
def project(client) -> dict:
    return client.post("/api/projects", json=RESEARCH_PROJECT).json()


@pytest.fixture
def engineering_project(client) -> dict:
    return client.post("/api/projects", json=ENGINEERING_PROJECT).json()


@pytest.fixture
def hypothesis(client, project) -> dict:
    question = client.post(
        f"/api/projects/{project['id']}/questions",
        json={"text": "Does tuning improve F1?"},
    ).json()
    return client.post(
        f"/api/projects/{project['id']}/hypotheses",
        json={"question_id": question["id"], "text": "Tuning raises F1 by 5 points."},
    ).json()


def test_experiment_lifecycle_and_refused_steps(client, project, hypothesis):
    created = client.post(
        f"/api/projects/{project['id']}/experiments",
        json={
            "title": "Baseline vs Tuned",
            "goal": "Compare F1.",
            "method": "5-fold CV",
            "data": [{"name": "Set A", "version": "v1", "place": "local/set-a"}],
            "settings": "lr=1e-4",
        },
    )
    assert created.status_code == 201
    exp = created.json()
    assert exp["state"] == "planned"
    assert exp["plan_version"] == 1
    assert exp["warnings"] == []
    assert exp["version"] == 1

    # Cannot conclude before starting
    assert (
        client.post(
            f"/api/experiments/{exp['id']}/conclude",
            json={"outcome": "failed", "conclusion": "No.", "version": 1},
        ).status_code
        == 409
    )

    # Cannot start without hypothesis
    assert (
        client.post(f"/api/experiments/{exp['id']}/start", json={"version": 1}).status_code == 409
    )

    # Set hypothesis, still missing measure
    with_h = client.patch(
        f"/api/experiments/{exp['id']}",
        json={"hypothesis_id": hypothesis["id"], "version": 1},
    ).json()
    assert with_h["plan_version"] == 1
    assert (
        client.post(f"/api/experiments/{exp['id']}/start", json={"version": 2}).status_code == 409
    )

    # Add measure and start
    with_m = client.patch(
        f"/api/experiments/{exp['id']}",
        json={"measures": [{"name": "F1", "unit": "score", "better": "higher"}], "version": 2},
    ).json()
    started = client.post(
        f"/api/experiments/{exp['id']}/start", json={"version": with_m["version"]}
    )
    assert started.status_code == 200
    assert started.json()["state"] == "running"

    # Cannot start twice
    assert (
        client.post(
            f"/api/experiments/{exp['id']}/start",
            json={"version": started.json()["version"]},
        ).status_code
        == 409
    )

    # Conclude without hypothesis_state leaves hypothesis untouched
    concluded = client.post(
        f"/api/experiments/{exp['id']}/conclude",
        json={
            "outcome": "failed",
            "conclusion": "Out of memory during fold 3.",
            "version": started.json()["version"],
        },
    )
    assert concluded.status_code == 200
    assert concluded.json()["state"] == "concluded"
    assert concluded.json()["outcome"] == "failed"
    assert client.get(f"/api/projects/{project['id']}/experiments").json()[0]["outcome"] == "failed"
    assert client.get(f"/api/projects/{project['id']}/hypotheses").json()[0]["state"] == "untested"


def test_concluding_can_optionally_update_hypothesis_state(client, project, hypothesis):
    exp = client.post(
        f"/api/projects/{project['id']}/experiments",
        json={
            "title": "Run with H",
            "hypothesis_id": hypothesis["id"],
            "measures": [{"name": "Accuracy", "unit": "%", "better": "higher"}],
        },
    ).json()
    started = client.post(f"/api/experiments/{exp['id']}/start", json={"version": 1}).json()
    concluded = client.post(
        f"/api/experiments/{exp['id']}/conclude",
        json={
            "outcome": "supports",
            "conclusion": "Clear gain across all folds.",
            "hypothesis_state": "supported",
            "version": started["version"],
        },
    )
    assert concluded.status_code == 200
    assert client.get(f"/api/projects/{project['id']}/hypotheses").json()[0]["state"] == "supported"


def test_changing_plan_after_start_keeps_old_plan_version(app, client, project, hypothesis):
    exp = client.post(
        f"/api/projects/{project['id']}/experiments",
        json={
            "title": "Plan V1",
            "hypothesis_id": hypothesis["id"],
            "settings": "batch=16",
            "measures": [{"name": "Loss", "unit": "", "better": "lower"}],
        },
    ).json()
    started = client.post(f"/api/experiments/{exp['id']}/start", json={"version": 1}).json()
    changed = client.patch(
        f"/api/experiments/{exp['id']}",
        json={"settings": "batch=32", "version": started["version"]},
    )
    assert changed.status_code == 200
    assert changed.json()["plan_version"] == 2
    assert changed.json()["settings"] == "batch=32"

    with app.state.engine.connect() as connection:
        row = connection.execute(
            text(
                "SELECT plan_version, snapshot FROM experiment_plan_versions "
                "WHERE experiment_id = :id"
            ),
            {"id": exp["id"]},
        ).first()
    assert row is not None
    assert row.plan_version == 1
    assert row.snapshot["settings"] == "batch=16"


def test_experiment_links_work_for_ticket_and_decision(client, project, hypothesis):
    exp = client.post(
        f"/api/projects/{project['id']}/experiments",
        json={"title": "Linked exp", "hypothesis_id": hypothesis["id"]},
    ).json()
    ticket = client.post(
        f"/api/projects/{project['id']}/tickets",
        json={"title": "Prep data", "description": "", "side": "research"},
    ).json()
    decision = client.post(
        f"/api/projects/{project['id']}/decisions",
        json={"text": "Use Set A", "reason": "Best quality."},
    ).json()

    assert (
        client.post(
            f"/api/projects/{project['id']}/links",
            json={
                "from_kind": "ticket",
                "from_id": ticket["id"],
                "to_kind": "experiment",
                "to_id": exp["id"],
            },
        ).status_code
        == 201
    )
    assert (
        client.post(
            f"/api/projects/{project['id']}/links",
            json={
                "from_kind": "decision",
                "from_id": decision["id"],
                "to_kind": "experiment",
                "to_id": exp["id"],
            },
        ).status_code
        == 201
    )
    assert (
        client.post(
            f"/api/projects/{project['id']}/links",
            json={
                "from_kind": "experiment",
                "from_id": exp["id"],
                "to_kind": "decision",
                "to_id": decision["id"],
            },
        ).status_code
        == 201
    )
    groups = client.get(f"/api/experiment/{exp['id']}/links").json()["groups"]
    kinds = {group["kind"] for group in groups}
    assert kinds == {"ticket", "decision", "hypothesis"}


def test_engineering_project_refuses_experiments(client, engineering_project):
    assert (
        client.post(
            f"/api/projects/{engineering_project['id']}/experiments",
            json={"title": "Nope"},
        ).status_code
        == 409
    )


def test_another_organization_sees_and_changes_nothing(client, stranger, project, hypothesis):
    exp = client.post(
        f"/api/projects/{project['id']}/experiments",
        json={"title": "Private", "hypothesis_id": hypothesis["id"]},
    ).json()

    assert stranger.get(f"/api/projects/{project['id']}/experiments").status_code == 404
    assert (
        stranger.post(
            f"/api/projects/{project['id']}/experiments", json={"title": "No"}
        ).status_code
        == 404
    )
    assert stranger.get(f"/api/experiments/{exp['id']}").status_code == 404
    assert (
        stranger.patch(
            f"/api/experiments/{exp['id']}", json={"title": "No", "version": 1}
        ).status_code
        == 404
    )
    assert (
        stranger.post(f"/api/experiments/{exp['id']}/start", json={"version": 1}).status_code == 404
    )
    assert (
        stranger.post(
            f"/api/experiments/{exp['id']}/conclude",
            json={"outcome": "failed", "conclusion": "No", "version": 1},
        ).status_code
        == 404
    )

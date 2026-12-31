from datetime import timedelta
from uuid import uuid4

import pytest
from sqlalchemy import text

from research_bridge_server.runs.models import SeriesPoint, downsample_series
from research_bridge_server.runs.repository import RunRepository

RESEARCH_PROJECT = {
    "name": "Run Project",
    "short_name": "RUN",
    "goal": "Track experiment runs.",
    "kind": "both",
}

ENGINEERING_PROJECT = {
    "name": "Bench Project",
    "short_name": "BNC",
    "goal": "Engineering benchmarks only.",
    "kind": "engineering",
}


@pytest.fixture
def project(client) -> dict:
    return client.post("/api/projects", json=RESEARCH_PROJECT).json()


@pytest.fixture
def engineering_project(client) -> dict:
    return client.post("/api/projects", json=ENGINEERING_PROJECT).json()


def make_ticket(client, project_id: str, title: str = "Run baseline") -> dict:
    response = client.post(
        f"/api/projects/{project_id}/tickets",
        json={"title": title, "side": "engineering"},
    )
    assert response.status_code == 201, response.text
    return response.json()


def make_experiment(client, project_id: str, title: str = "Baseline sweep") -> dict:
    response = client.post(
        f"/api/projects/{project_id}/experiments",
        json={"title": title},
    )
    assert response.status_code == 201, response.text
    return response.json()


def test_run_requires_ticket_or_experiment_and_works_without_experiment(client, project):
    refused = client.post(f"/api/projects/{project['id']}/runs", json={})
    assert refused.status_code == 422

    ticket = make_ticket(client, project["id"])
    created = client.post(
        f"/api/projects/{project['id']}/runs",
        json={
            "ticket": ticket["id"],
            "commit": "abc1234",
            "has_uncommitted_changes": True,
            "changed_files": ["train.py"],
            "seed": 42,
            "settings": {"lr": 0.001, "epochs": 10},
            "environment": {"python": "3.13"},
            "computer": "lab-gpu-1",
            "results": [
                {
                    "name": "accuracy",
                    "value": 0.8,
                    "unit": "share",
                    "correct_count": 80,
                    "total_count": 100,
                }
            ],
            "files": [
                {
                    "name": "metrics.json",
                    "size": 128,
                    "sha256": "deadbeef" * 8,
                    "place": "local://metrics.json",
                }
            ],
        },
    )
    assert created.status_code == 201, created.text
    run = created.json()
    assert run["number"] == 1
    assert run["state"] == "finished"
    assert run["ticket"] == ticket["id"]
    assert run["experiment"] is None
    assert run["commit"] == "abc1234"
    assert run["has_uncommitted_changes"] is True
    assert run["changed_files"] == ["train.py"]
    assert run["seed"] == 42
    assert run["sent_by"] == "typed_by_person"
    assert "code_not_committed" in run["warnings"]
    assert "only_one_run" in run["warnings"]
    assert "no_commit" not in run["warnings"]
    assert "no_seed" not in run["warnings"]
    assert len(run["files"]) == 1
    assert run["files"][0]["name"] == "metrics.json"

    result = run["results"][0]
    assert result["name"] == "accuracy"
    assert result["value"] == "0.8"
    assert result["source"] == "typed_by_person"
    assert result["range"]["kind"] == "wilson_95"
    assert result["range"]["low"] < 0.8 < result["range"]["high"]
    assert result["run_count"] == 1


def test_run_works_in_engineering_project(client, engineering_project):
    ticket = make_ticket(client, engineering_project["id"], "Benchmark parser")
    created = client.post(
        f"/api/projects/{engineering_project['id']}/runs",
        json={
            "ticket": ticket["id"],
            "results": [{"name": "latency_ms", "value": 12.5, "unit": "ms"}],
        },
    )
    assert created.status_code == 201, created.text
    run = created.json()
    assert run["warnings"] == ["no_commit", "no_seed", "only_one_run"]
    listed = client.get(f"/api/projects/{engineering_project['id']}/runs?ticket={ticket['id']}")
    assert listed.status_code == 200
    assert [item["id"] for item in listed.json()] == [run["id"]]


def test_repeated_and_late_events_and_no_news_after_ten_minutes(app, client, clock, project):
    experiment = make_experiment(client, project["id"])
    created = client.post(
        f"/api/projects/{project['id']}/runs",
        json={"experiment": experiment["id"], "state": "running", "commit": "a1b2c3", "seed": 7},
    )
    assert created.status_code == 201
    run_id = created.json()["id"]
    first_signal = clock.now

    # Find organization_id of the run so we can insert events via RunRepository.
    with app.state.engine.begin() as conn:
        org_id = conn.scalar(text("SELECT organization_id FROM run WHERE id = :id"), {"id": run_id})
        store = RunRepository(conn, str(org_id))
        assert store.insert_event_if_new(
            {
                "id": str(uuid4()),
                "project_id": project["id"],
                "run_id": run_id,
                "number": 2,
                "kind": "metric",
                "name": "loss",
                "step": 2,
                "value": 0.4,
                "payload": {},
                "at": first_signal + timedelta(minutes=2),
            }
        )
        # Repeat of number 2 is dropped.
        assert not store.insert_event_if_new(
            {
                "id": str(uuid4()),
                "project_id": project["id"],
                "run_id": run_id,
                "number": 2,
                "kind": "metric",
                "name": "loss",
                "step": 2,
                "value": 999.0,
                "payload": {},
                "at": first_signal + timedelta(minutes=2),
            }
        )
        # Late event number 1 is saved, and last_signal_at does not move backwards.
        assert store.insert_event_if_new(
            {
                "id": str(uuid4()),
                "project_id": project["id"],
                "run_id": run_id,
                "number": 1,
                "kind": "metric",
                "name": "loss",
                "step": 1,
                "value": 0.8,
                "payload": {},
                "at": first_signal + timedelta(seconds=30),
            }
        )
        store.update_run_signal(run_id, last_signal_at=first_signal + timedelta(minutes=2))
        store.update_run_signal(run_id, last_signal_at=first_signal + timedelta(seconds=30))

    events = client.get(f"/api/runs/{run_id}/events").json()
    assert [event["number"] for event in events] == [1, 2]
    assert [event["value"] for event in events] == [0.8, 0.4]

    after_one = client.get(f"/api/runs/{run_id}/events?after=1&kind=metric").json()
    assert [event["number"] for event in after_one] == [2]

    # Advance 11 minutes from the start (9 minutes after the last signal): still running.
    clock.now = first_signal + timedelta(minutes=11)
    still_running = client.get(f"/api/runs/{run_id}").json()
    assert still_running["state"] == "running"
    assert "no_news" not in still_running["warnings"]

    # Advance 13 minutes from the start (11 minutes after the last signal): no_news, never failed.
    clock.now = first_signal + timedelta(minutes=13)
    silent = client.get(f"/api/runs/{run_id}").json()
    assert silent["state"] == "no_news"
    assert "no_news" in silent["warnings"]
    assert silent["state"] != "failed"

    filtered = client.get(f"/api/projects/{project['id']}/runs?state=no_news").json()
    assert [item["id"] for item in filtered] == [run_id]


def test_series_downsamples_100000_points_keeping_extrema(clock):
    total = 100_000
    points = [
        SeriesPoint(
            number=i + 1,
            step=i,
            value=-50.0 if i == 33_333 else (99.0 if i == 77_777 else float(i % 10)),
            at=clock.now,
        )
        for i in range(total)
    ]
    sampled = downsample_series(points)
    assert len(sampled) == 1000
    assert sampled[0] == points[0]
    assert sampled[-1] == points[-1]
    assert any(p.value == -50.0 and p.step == 33_333 for p in sampled)
    assert any(p.value == 99.0 and p.step == 77_777 for p in sampled)
    assert [p.step for p in sampled] == sorted(p.step for p in sampled)


def test_corrected_result_keeps_history_and_flags_claim(client, project):
    experiment = make_experiment(client, project["id"])
    run = client.post(
        f"/api/projects/{project['id']}/runs",
        json={
            "experiment": experiment["id"],
            "commit": "abc123",
            "seed": 1,
            "results": [{"name": "accuracy", "value": "81.4", "unit": "%"}],
        },
    ).json()
    result_id = run["results"][0]["id"]

    claim = client.post(
        f"/api/projects/{project['id']}/claims",
        json={"text": "Accuracy exceeds 80%."},
    ).json()
    proof = client.post(
        f"/api/claims/{claim['id']}/proofs",
        json={"kind": "run", "target_id": result_id, "meaning": "supports"},
    )
    assert proof.status_code == 201, proof.text

    before = client.get(f"/api/claims/{claim['id']}").json()
    assert "result_changed" not in before["flags"]

    corrected = client.post(
        f"/api/runs/{run['id']}/correct",
        json={"result": "accuracy", "value": "80.1", "reason": "Removed duplicate rows"},
    )
    assert corrected.status_code == 200, corrected.text
    versions = corrected.json()["results"][0]["versions"]
    assert [v["value"] for v in versions] == ["81.4", "80.1"]
    assert versions[1]["reason"] == "Removed duplicate rows"
    assert versions[1]["source"] == "typed_by_person"

    after = client.get(f"/api/claims/{claim['id']}").json()
    assert "result_changed" in after["flags"]

    # Links from the run include both its experiment and the claim using its result.
    groups = {
        group["kind"]: group["items"]
        for group in client.get(f"/api/run/{run['id']}/links").json()["groups"]
    }
    assert any(item["id"] == experiment["id"] for item in groups.get("experiment", []))
    assert any(item["id"] == claim["id"] for item in groups.get("claim", []))


def test_compare_excludes_not_valid_runs_and_reports_differing_settings(client, project):
    experiment = make_experiment(client, project["id"])
    r1 = client.post(
        f"/api/projects/{project['id']}/runs",
        json={
            "experiment": experiment["id"],
            "settings": {"lr": 0.001, "batch": 32},
            "results": [{"name": "accuracy", "value": 80.0}],
        },
    ).json()
    r2 = client.post(
        f"/api/projects/{project['id']}/runs",
        json={
            "experiment": experiment["id"],
            "settings": {"lr": 0.01, "batch": 32},
            "results": [{"name": "accuracy", "value": 90.0}],
        },
    ).json()
    r3 = client.post(
        f"/api/projects/{project['id']}/runs",
        json={
            "experiment": experiment["id"],
            "settings": {"lr": 0.1, "batch": 32},
            "results": [{"name": "accuracy", "value": 10.0}],
        },
    ).json()

    invalidated = client.post(
        f"/api/runs/{r3['id']}/invalidate",
        json={"reason": "Wrong dataset split"},
    )
    assert invalidated.status_code == 200
    assert invalidated.json()["state"] == "not_valid"

    # Range on r1 uses the two valid runs (80.0 to 90.0), excluding r3.
    r1_now = client.get(f"/api/runs/{r1['id']}").json()
    assert r1_now["results"][0]["range"]["kind"] == "min_max"
    assert r1_now["results"][0]["range"]["low"] == 80.0
    assert r1_now["results"][0]["range"]["high"] == 90.0
    assert r1_now["results"][0]["run_count"] == 2

    ids = f"{r1['id']},{r2['id']},{r3['id']}"
    compared = client.get(f"/api/projects/{project['id']}/runs/compare?ids={ids}")
    assert compared.status_code == 200, compared.text
    data = compared.json()
    assert data["result_columns"] == ["accuracy"]
    assert list(data["differing_settings"].keys()) == ["lr"]
    assert data["averages"]["accuracy"] == 85.0
    assert len(data["excluded_runs"]) == 1
    assert data["excluded_runs"][0]["id"] == r3["id"]
    assert data["excluded_runs"][0]["reason"] == "Wrong dataset split"


def test_another_organization_sees_and_changes_nothing(client, stranger, project):
    ticket = make_ticket(client, project["id"])
    run = client.post(
        f"/api/projects/{project['id']}/runs",
        json={
            "ticket": ticket["id"],
            "results": [{"name": "f1", "value": 0.5}],
        },
    ).json()

    assert stranger.get(f"/api/projects/{project['id']}/runs").status_code == 404
    assert (
        stranger.post(
            f"/api/projects/{project['id']}/runs", json={"ticket": ticket["id"]}
        ).status_code
        == 404
    )
    assert (
        stranger.get(f"/api/projects/{project['id']}/runs/compare?ids={run['id']}").status_code
        == 404
    )
    assert stranger.get(f"/api/runs/{run['id']}").status_code == 404
    assert stranger.get(f"/api/runs/{run['id']}/events").status_code == 404
    assert stranger.get(f"/api/runs/{run['id']}/series?name=f1").status_code == 404
    assert (
        stranger.post(
            f"/api/runs/{run['id']}/correct",
            json={"result": "f1", "value": 0.9, "reason": "nope"},
        ).status_code
        == 404
    )
    assert (
        stranger.post(f"/api/runs/{run['id']}/invalidate", json={"reason": "nope"}).status_code
        == 404
    )


def test_qa_fixes_validation_late_events_and_protected_corrections(client, project, clock):
    ticket = make_ticket(client, project["id"])
    # Missing result value or duplicate result name -> 422 (never 500).
    assert (
        client.post(
            f"/api/projects/{project['id']}/runs",
            json={"ticket": ticket["id"], "results": [{"name": "acc"}]},
        ).status_code
        == 422
    )
    assert (
        client.post(
            f"/api/projects/{project['id']}/runs",
            json={
                "ticket": ticket["id"],
                "results": [{"name": "acc", "value": 1}, {"name": "acc", "value": 2}],
            },
        ).status_code
        == 422
    )
    # Person cannot spoof counted_again or sent_by_script.
    assert (
        client.post(
            f"/api/projects/{project['id']}/runs",
            json={"ticket": ticket["id"], "sent_by": "counted_again"},
        ).status_code
        == 422
    )
    assert (
        client.post(
            f"/api/projects/{project['id']}/runs",
            json={
                "ticket": ticket["id"],
                "results": [{"name": "acc", "value": 1, "source": "sent_by_script"}],
            },
        ).status_code
        == 422
    )
    # Non-finite result and negative file size -> 422.
    assert (
        client.post(
            f"/api/projects/{project['id']}/runs",
            json={"ticket": ticket["id"], "results": [{"name": "acc", "value": "nan"}]},
        ).status_code
        == 422
    )
    assert (
        client.post(
            f"/api/projects/{project['id']}/runs",
            json={
                "ticket": ticket["id"],
                "files": [
                    {"name": "a.bin", "size": -5, "sha256": "0" * 64, "place": "local://a.bin"}
                ],
            },
        ).status_code
        == 422
    )
    # Unknown state filter -> 422; unknown compare id -> 404.
    assert client.get(f"/api/projects/{project['id']}/runs?state=zzz").status_code == 422
    assert client.get(f"/api/projects/{project['id']}/runs/compare?ids=nope").status_code == 404

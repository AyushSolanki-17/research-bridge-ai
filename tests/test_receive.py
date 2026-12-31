import json
import sys
from pathlib import Path
from uuid import uuid4

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "library" / "src"))

from research_bridge._otlp import encode_otlp_logs

RESEARCH_PROJECT = {
    "name": "Receive Project",
    "short_name": "LDM",
    "goal": "Receive OTLP runs from scripts.",
    "kind": "both",
}


@pytest.fixture
def project(client) -> dict:
    return client.post("/api/projects", json=RESEARCH_PROJECT).json()


@pytest.fixture
def ticket(client, project) -> dict:
    return client.post(
        f"/api/projects/{project['id']}/tickets",
        json={"title": "Train baseline", "side": "engineering"},
    ).json()


def test_receive_otlp_events_creates_run_and_deduplicates(client, project, ticket):
    key = client.post(
        f"/api/projects/{project['id']}/script-keys",
        json={"name": "Trainer"},
    ).json()["secret"]
    run_id = str(uuid4())
    events = [
        {
            "run_id": run_id,
            "number": 1,
            "kind": "start",
            "target": ticket["key"],
            "commit": "abc123",
            "seed": 42,
            "settings": {"lr": 0.001},
        },
        {"run_id": run_id, "number": 2, "kind": "metric", "name": "loss", "step": 1, "value": 0.9},
        {"run_id": run_id, "number": 3, "kind": "result", "name": "accuracy", "value": "0.85"},
        {"run_id": run_id, "number": 4, "kind": "finish"},
    ]
    body = json.dumps(encode_otlp_logs(events)).encode("utf-8")
    headers = {"Authorization": f"Bearer {key}", "Content-Type": "application/json"}

    first = client.post("/api/otlp/v1/logs", content=body, headers=headers)
    assert first.status_code == 200, first.text
    assert first.json()["accepted"] == 4
    assert first.json()["duplicates"] == 0

    # Re-sending the exact same batch drops duplicates cleanly.
    second = client.post("/api/otlp/v1/logs", content=body, headers=headers)
    assert second.status_code == 200
    assert second.json()["accepted"] == 0
    assert second.json()["duplicates"] == 4

    run = client.get(f"/api/runs/{run_id}").json()
    assert run["state"] == "finished"
    assert run["ticket"] == ticket["id"]
    assert run["sent_by"] == "sent_by_script"
    assert run["results"][0]["value"] == "0.85"
    assert run["results"][0]["source"] == "sent_by_script"

    series = client.get(f"/api/runs/{run_id}/series?name=loss").json()
    assert len(series) == 1
    assert series[0]["value"] == 0.9


def test_wrong_key_and_other_project_are_refused(client, project, ticket):
    other_project = client.post(
        "/api/projects",
        json={"name": "Other", "short_name": "OTH", "goal": "Other.", "kind": "both"},
    ).json()
    other_key = client.post(
        f"/api/projects/{other_project['id']}/script-keys",
        json={"name": "Other key"},
    ).json()["secret"]

    payload = encode_otlp_logs(
        [
            {
                "run_id": str(uuid4()),
                "number": 1,
                "kind": "start",
                "target": ticket["key"],
            }
        ]
    )
    bad = client.post(
        "/api/otlp/v1/logs",
        json=payload,
        headers={"Authorization": "Bearer rb_invalid"},
    )
    assert bad.status_code == 401

    cross = client.post(
        "/api/otlp/v1/logs",
        json=payload,
        headers={"Authorization": f"Bearer {other_key}"},
    )
    assert cross.status_code == 403

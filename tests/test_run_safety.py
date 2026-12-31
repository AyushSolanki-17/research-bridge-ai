"""Runs and requests that are too large, broken, repeated or hostile."""

import json
from uuid import uuid4

import pytest
from test_receive import encode_otlp_logs

PROJECT = {"name": "Safe", "short_name": "SAF", "goal": "Runs.", "kind": "both"}
RECEIVE = "/api/otlp/v1/logs"
MEGABYTE = 1024 * 1024


@pytest.fixture
def project(client) -> dict:
    return client.post("/api/projects", json=PROJECT).json()


@pytest.fixture
def ticket(client, project) -> dict:
    body = {"title": "Train", "side": "engineering"}
    return client.post(f"/api/projects/{project['id']}/tickets", json=body).json()


def send(client, events: list[dict]):
    return client.post(RECEIVE, json=encode_otlp_logs(events))


def test_a_row_that_cannot_be_a_run_leaves_nothing_behind(client, project, ticket):
    answer = client.post(
        f"/api/projects/{project['id']}/runs/import",
        params={
            "filename": "runs.csv",
            "ticket": ticket["id"],
            "settings": "lr",
            "results": "score",
        },
        content=b"lr,score\n0.1,0.8\n0.2,nan\n0.3,0.9\n",
    ).json()

    assert (answer["new"], [error["line"] for error in answer["errors"]]) == (2, [3])
    runs = client.get(f"/api/projects/{project['id']}/runs").json()
    assert sorted(run["settings"]["lr"] for run in runs) == ["0.1", "0.3"]


@pytest.mark.parametrize(
    ("path", "megabytes"),
    [(RECEIVE, 6), ("/api/projects", 11), ("/mcp", 11), ("/api/projects/x/runs/import", 201)],
)
def test_a_body_without_a_length_is_counted_while_it_arrives(client, path, megabytes):
    sent = 0

    def body():
        nonlocal sent
        for _ in range(megabytes + 50):
            sent += 1
            yield b" " * MEGABYTE

    headers = {"Content-Type": "application/json", "Accept": "application/json, text/event-stream"}
    answer = client.post(path, content=body(), headers=headers)

    assert answer.status_code == 413
    assert answer.json()["request_id"] == answer.headers["X-Request-ID"]


def test_a_run_id_of_another_organization_gives_a_clear_refusal(client, stranger, ticket):
    run_id = str(uuid4())
    project = stranger.post("/api/projects", json=PROJECT).json()
    body = {"title": "Theirs", "side": "engineering"}
    theirs = stranger.post(f"/api/projects/{project['id']}/tickets", json=body).json()
    start = {"run_id": run_id, "number": 1, "kind": "start"}
    assert send(client, [start | {"target": ticket["key"]}]).status_code == 200

    answer = send(stranger, [start | {"target": theirs["key"]}])

    assert answer.status_code == 409
    assert "run_id" in answer.json()["detail"]


def test_a_ticket_key_cannot_put_code_in_a_notebook(client, project):
    attack = '"); import os; os.system("bad"); ("'
    notebook = client.get(
        f"/api/projects/{project['id']}/notebook", params={"ticket": attack, "for": "colab"}
    )

    if notebook.status_code == 200:
        source = "".join(line for cell in notebook.json()["cells"] for line in cell["source"])
        assert json.dumps(attack) in source


def test_more_repeated_answers_than_one_query_can_name(client, ticket):
    run_id = str(uuid4())
    rows = [{"document_id": "same", "right": True}] * 14_000
    parts = [
        {"run_id": run_id, "number": n, "kind": "predictions", "rows": rows, "more": n < 5}
        for n in range(1, 6)
    ]
    start = {"run_id": run_id, "number": 0, "kind": "start", "target": ticket["key"]}
    assert send(client, [start]).status_code == 200
    for part in parts:
        assert send(client, [part]).status_code == 200

    recount = client.get(f"/api/runs/{run_id}").json()["recount"]
    assert (recount["documents"], recount["repeated"]) == (1, 69_999)


def test_equal_event_numbers_in_one_batch_are_saved_once(client, ticket):
    run_id = str(uuid4())
    start = {"run_id": run_id, "number": 1, "kind": "start", "target": ticket["key"]}
    metric = {"run_id": run_id, "number": 2, "kind": "metric", "name": "loss", "value": 0.5}

    answer = send(client, [start, metric, metric | {"value": 0.9}, metric]).json()

    assert (answer["accepted"], answer["duplicates"]) == (2, 2)
    assert [e["value"] for e in client.get(f"/api/runs/{run_id}/events").json()] == [None, 0.5]

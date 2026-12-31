import json
import threading
from uuid import uuid4

import pytest
from test_receive import encode_otlp_logs

from research_bridge_server.core.exceptions import AppError
from research_bridge_server.paper_search.openalex_client import OpenAlexError
from research_bridge_server.paper_search.router import get_openalex

PROJECT = {"name": "One", "short_name": "ONE", "goal": "Runs.", "kind": "both"}


@pytest.fixture
def project(client) -> dict:
    return client.post("/api/projects", json=PROJECT).json()


def add_ticket(client, project) -> dict:
    body = {"title": "Train", "side": "engineering"}
    return client.post(f"/api/projects/{project['id']}/tickets", json=body).json()


def test_a_failure_of_openalex_has_the_same_shape_as_every_error(app, client):
    class Broken:
        async def search(self, _text):
            raise OpenAlexError(502, "OpenAlex does not answer. Try again.")

    app.dependency_overrides[get_openalex] = Broken
    answer = client.get("/api/search?q=attention")

    assert answer.status_code == 502
    assert answer.json()["request_id"] == answer.headers["X-Request-ID"]


def test_an_error_names_its_code_and_each_wrong_field(client, project):
    missing = client.get("/api/tickets/nothing")
    assert missing.headers["content-type"] == "application/problem+json"
    assert missing.json() == {
        "type": "about:blank",
        "title": "Not Found",
        "status": 404,
        "detail": missing.json()["detail"],
        "code": "ticket_not_found",
        "request_id": missing.headers["X-Request-ID"],
    }

    wrong = client.post(f"/api/projects/{project['id']}/tickets", json={"side": "engineering"})
    assert wrong.status_code == 422
    assert wrong.json()["code"] == "invalid_input"
    assert wrong.json()["errors"] == [{"field": "title", "message": "Field required."}]


def test_every_refusal_has_its_own_code():
    def below(kind: type[AppError]) -> list[type[AppError]]:
        return [kind, *(found for child in kind.__subclasses__() for found in below(child))]

    kinds = [kind for kind in below(AppError) if kind.__module__.startswith("research_bridge")]
    codes = [kind.code for kind in kinds]
    assert len(codes) == len(set(codes)), sorted(code for code in codes if codes.count(code) > 1)


def test_a_refused_batch_saves_nothing(client, project):
    other = client.post("/api/projects", json=PROJECT | {"short_name": "TWO"}).json()
    key = client.post(f"/api/projects/{project['id']}/script-keys", json={"name": "k"}).json()
    ours, theirs = add_ticket(client, project)["key"], add_ticket(client, other)["key"]
    run_id = str(uuid4())
    events = [
        {"run_id": run_id, "number": 1, "kind": "start", "target": ours},
        {"run_id": str(uuid4()), "number": 1, "kind": "start", "target": theirs},
    ]

    refused = client.post(
        "/api/otlp/v1/logs",
        content=json.dumps(encode_otlp_logs(events)),
        headers={"Authorization": f"Bearer {key['secret']}"},
    )

    assert refused.status_code == 403
    assert client.get(f"/api/runs/{run_id}").status_code == 404


def test_saving_runs_does_not_stop_other_requests(client, project, monkeypatch):
    """The server's loop must stay free while the database works."""
    from research_bridge_server.run_ingestion import router

    ticket = add_ticket(client, project)
    loop_threads: list[str] = []
    real = router._receive

    def spy(*args):
        loop_threads.append(threading.current_thread().name)
        return real(*args)

    monkeypatch.setattr(router, "_receive", spy)
    event = {"run_id": str(uuid4()), "number": 1, "kind": "start", "target": ticket["key"]}
    assert client.post("/api/otlp/v1/logs", json=encode_otlp_logs([event])).status_code == 200

    assert loop_threads[0].startswith("AnyIO worker thread")

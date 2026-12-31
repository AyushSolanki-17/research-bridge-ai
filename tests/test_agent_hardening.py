"""Edge-case and bad-input tests ensuring wrong requests return 4xx, never 500."""

import json

from work import Work


def test_naive_expires_at_is_refused_with_422_not_500(client):
    work = Work(client, kind="engineering")
    response = client.post(
        "/api/agents/connections",
        json={"name": "Naive", "project_ids": [work.id], "expires_at": "2030-01-01T00:00:00"},
    )
    assert response.status_code == 422, response.text


def test_non_finite_limits_are_refused_with_422_not_500(client):
    work = Work(client, kind="engineering")
    ticket = work.add(title="Non-finite check")
    for raw_number in ("NaN", "Infinity", "-Infinity"):
        raw_body = json.dumps({"ticket_id": ticket["id"], "limits": {"budget": 0}}).replace(
            ": 0", f": {raw_number}"
        )
        response = client.post(
            f"{work.path}/tasks",
            content=raw_body,
            headers={"Content-Type": "application/json"},
        )
        assert response.status_code == 422, f"{raw_number}: {response.status_code} {response.text}"


def test_missing_empty_huge_and_repeated_inputs_return_4xx(client):
    work = Work(client, kind="engineering")
    ticket = work.add(title="Input checks")

    assert client.post("/api/agents/connections", json={}).status_code == 422
    assert (
        client.post(
            "/api/agents/connections",
            json={"name": "   ", "project_ids": [work.id], "expires_at": "2030-01-01T00:00:00Z"},
        ).status_code
        == 422
    )
    assert (
        client.post(
            "/api/agents/connections",
            json={
                "name": "x" * 201,
                "project_ids": [work.id],
                "expires_at": "2030-01-01T00:00:00Z",
            },
        ).status_code
        == 422
    )
    assert (
        client.post(
            "/api/agents/connections",
            json={
                "name": "Ghost",
                "project_ids": ["does-not-exist"],
                "expires_at": "2030-01-01T00:00:00Z",
            },
        ).status_code
        == 404
    )

    assert client.post(f"{work.path}/tasks", json={}).status_code == 422
    assert (
        client.post(
            f"{work.path}/tasks",
            json={"ticket_id": ticket["id"], "sprint_id": "both-set"},
        ).status_code
        == 422
    )
    assert client.get("/api/tasks/does-not-exist").status_code == 404
    assert client.post("/api/tasks/does-not-exist/take-back").status_code == 404
    assert (
        client.post(
            "/api/agent-questions/does-not-exist/answer", json={"answer": "yes"}
        ).status_code
        == 404
    )
    assert client.get("/api/agents/setup", params={"agent": "unknown-agent"}).status_code == 422
    assert client.get("/api/agents/connections/does-not-exist/test").status_code == 404
    assert client.get("/api/tickets/does-not-exist/work").status_code == 404
    assert client.get("/api/projects/does-not-exist/agent-activity").status_code == 404
    assert client.get("/api/projects/does-not-exist/suggestions").status_code == 404
    assert client.post("/api/suggestions/does-not-exist/accept", json={}).status_code == 404
    assert (
        client.post("/api/suggestions/does-not-exist/refuse", json={"reason": "no"}).status_code
        == 404
    )

    # Queueing the same ticket twice does not duplicate it.
    first = client.post(f"{work.path}/tasks", json={"ticket_id": ticket["id"]})
    second = client.post(f"{work.path}/tasks", json={"ticket_id": ticket["id"]})
    assert first.status_code == 201
    assert second.status_code == 201
    assert second.json() == []

    # Reviewing a ticket still in To do gets a clear 409, not 500.
    review_todo = client.post(
        f"/api/tickets/{ticket['id']}/review",
        json={"decision": "approve", "comment": "", "version": ticket["version"]},
    )
    assert review_todo.status_code == 409

import logging
from datetime import timedelta

import pytest
from sqlalchemy import text

from research_bridge_server.core.http.request_rules import MAX_REQUEST_BYTES
from research_bridge_server.script_keys.models import KeyRateLimiter, hash_key
from research_bridge_server.script_keys.service import verify_script_key

RESEARCH_PROJECT = {
    "name": "Keys Project",
    "short_name": "KEY",
    "goal": "Test script keys.",
    "kind": "both",
}


@pytest.fixture
def project(client) -> dict:
    return client.post("/api/projects", json=RESEARCH_PROJECT).json()


def test_create_list_cancel_script_key_and_store_only_hash(app, client, clock, project):
    created = client.post(
        f"/api/projects/{project['id']}/script-keys",
        json={"name": "Lab GPU"},
    )
    assert created.status_code == 201, created.text
    data = created.json()
    secret = data["secret"]
    assert secret.startswith("rb_")
    assert data["last_four"] == secret[-4:]
    assert data["ends_on"] == (clock.now.date() + timedelta(days=90)).isoformat()

    # The raw secret is never stored in the database.
    with app.state.engine.connect() as conn:
        stored_hash = conn.scalar(
            text("SELECT key_hash FROM script_key WHERE id = :id"),
            {"id": data["id"]},
        )
    assert stored_hash == hash_key(secret)
    assert secret not in str(stored_hash)

    # Listing does not return the secret.
    listed = client.get(f"/api/projects/{project['id']}/script-keys").json()
    assert len(listed) == 1
    assert "secret" not in listed[0]

    # Verification succeeds while active and records last_used_at / last_used_from.
    with app.state.engine.begin() as conn:
        verified = verify_script_key(conn, secret, now=clock.now, from_ip="127.0.0.1")
    assert verified is not None
    assert verified.project_id == project["id"]

    # After cancelling, the key stops working and disappears from active list.
    cancelled = client.delete(f"/api/script-keys/{data['id']}")
    assert cancelled.status_code == 204
    assert client.get(f"/api/projects/{project['id']}/script-keys").json() == []
    with app.state.engine.begin() as conn:
        assert verify_script_key(conn, secret, now=clock.now, from_ip="127.0.0.1") is None


def test_ended_key_is_refused(app, client, clock, project):
    custom_end = (clock.now.date() + timedelta(days=2)).isoformat()
    created = client.post(
        f"/api/projects/{project['id']}/script-keys",
        json={"name": "Short key", "ends_on": custom_end},
    )
    assert created.status_code == 201
    secret = created.json()["secret"]

    clock.pass_days(3)
    with app.state.engine.begin() as conn:
        assert verify_script_key(conn, secret, now=clock.now, from_ip="127.0.0.1") is None


def test_script_key_is_refused_on_every_other_route_and_never_logged(client, project, caplog):
    secret = client.post(
        f"/api/projects/{project['id']}/script-keys",
        json={"name": "CI runner"},
    ).json()["secret"]
    headers = {"Authorization": f"Bearer {secret}"}

    with caplog.at_level(logging.INFO):
        assert client.get("/api/projects", headers=headers).status_code == 403
        assert client.get(f"/api/projects/{project['id']}/runs", headers=headers).status_code == 403
        assert (
            client.get(f"/api/projects/{project['id']}/script-keys", headers=headers).status_code
            == 403
        )
        assert client.get("/api/health", headers=headers).status_code == 403

    assert secret not in caplog.text


def test_size_and_rate_limits(client, project):
    oversized = b"x" * (MAX_REQUEST_BYTES + 1)
    response = client.post(
        "/api/otlp/v1/logs",
        content=oversized,
        headers={"Content-Type": "application/json"},
    )
    assert response.status_code == 413

    limiter = KeyRateLimiter(max_requests=2, window_seconds=60.0)
    assert limiter.allow("k1", now_monotonic=10.0) is True
    assert limiter.allow("k1", now_monotonic=20.0) is True
    assert limiter.allow("k1", now_monotonic=30.0) is False
    assert limiter.allow("k1", now_monotonic=71.0) is True


def test_another_organization_cannot_manage_keys(client, stranger, project):
    key_id = client.post(
        f"/api/projects/{project['id']}/script-keys",
        json={"name": "Mine"},
    ).json()["id"]
    assert stranger.get(f"/api/projects/{project['id']}/script-keys").status_code == 404
    assert (
        stranger.post(
            f"/api/projects/{project['id']}/script-keys",
            json={"name": "Stolen"},
        ).status_code
        == 404
    )
    assert stranger.delete(f"/api/script-keys/{key_id}").status_code == 404


def test_qa_key_name_length_and_existing_run_cross_project_refusal(client, project):
    too_long = "a" * 101
    assert (
        client.post(
            f"/api/projects/{project['id']}/script-keys",
            json={"name": too_long},
        ).status_code
        == 422
    )

    other_project = client.post(
        "/api/projects",
        json={"name": "Other Keys", "short_name": "OTK", "goal": "Other.", "kind": "both"},
    ).json()
    other_ticket = client.post(
        f"/api/projects/{other_project['id']}/tickets",
        json={"title": "Other ticket", "side": "engineering"},
    ).json()
    other_run = client.post(
        f"/api/projects/{other_project['id']}/runs",
        json={"ticket": other_ticket["id"]},
    ).json()
    project_key = client.post(
        f"/api/projects/{project['id']}/script-keys",
        json={"name": "Key A"},
    ).json()["secret"]

    # Key for project A cannot append events to an existing run of project B.
    payload = {
        "resourceLogs": [
            {
                "scopeLogs": [
                    {
                        "logRecords": [
                            {
                                "attributes": [
                                    {"key": "run_id", "value": {"stringValue": other_run["id"]}},
                                    {"key": "number", "value": {"intValue": "1"}},
                                    {"key": "kind", "value": {"stringValue": "finish"}},
                                ]
                            }
                        ]
                    }
                ]
            }
        ]
    }
    response = client.post(
        "/api/otlp/v1/logs",
        json=payload,
        headers={"Authorization": f"Bearer {project_key}"},
    )
    assert response.status_code == 403

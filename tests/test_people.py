"""People, two roles (owner/member), invitations and history author names."""

from datetime import timedelta
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from local_database import LOCAL_SERVER, full_text, run_sql
from sqlalchemy import text

from research_bridge_server.accounts.service import ensure_setup_code
from research_bridge_server.app import create_app
from research_bridge_server.core.dependencies import current_time
from research_bridge_server.database.engine import open_engine, transaction
from research_bridge_server.database.upgrade import upgrade_database

PUBLIC_URL = "https://lab.example.org"
PASSWORD = "a long plain password"  # noqa: S105


@pytest.fixture
def server_db():
    address = LOCAL_SERVER.set(database=f"test-{uuid4().hex}")
    upgrade_database(address)
    yield address
    run_sql(LOCAL_SERVER, f'DROP DATABASE "{address.database}" WITH (FORCE)')


@pytest.fixture
def server_app(server_db, clock):
    app = create_app(
        {
            "APP_MODE": "server",
            "PUBLIC_URL": PUBLIC_URL,
            "DATABASE_URL": full_text(server_db),
        }
    )
    app.dependency_overrides[current_time] = lambda: clock.now
    yield app
    app.state.engine.dispose()


@pytest.fixture
def owner(server_app, server_db) -> TestClient:
    engine = open_engine(server_db)
    try:
        with transaction(engine) as connection:
            code = ensure_setup_code(connection)
    finally:
        engine.dispose()
    client = TestClient(server_app, base_url=PUBLIC_URL, client=("203.0.113.1", 1))
    response = client.post(
        "/api/setup",
        json={"name": "Ada", "email": "ada@lab.example", "password": PASSWORD, "setup_code": code},
    )
    assert response.status_code == 201
    return client


def _invite_and_accept(
    owner: TestClient,
    server_app,
    name: str,
    email: str,
    role: str = "member",
) -> tuple[str, TestClient]:
    created = owner.post("/api/invitations", json={"name": name, "role": role})
    assert created.status_code == 201
    token = created.json()["token"]

    member = TestClient(server_app, base_url=PUBLIC_URL, client=("203.0.113.2", 1))
    opened = member.get(f"/api/invitations/open/{token}")
    assert opened.status_code == 200
    assert opened.json()["name"] == name
    assert opened.json()["role"] == role

    accepted = member.post(
        f"/api/invitations/open/{token}",
        json={"email": email, "password": PASSWORD},
    )
    assert accepted.status_code == 201
    return accepted.json()["person"]["id"], member


def test_only_owner_sees_emails_and_manages_people_and_invitations(owner, server_app):
    owner_people = owner.get("/api/people").json()
    assert owner_people[0]["email"] == "ada@lab.example"

    member_id, member = _invite_and_accept(owner, server_app, "Grace", "grace@lab.example")

    member_people = member.get("/api/people").json()
    assert len(member_people) == 2
    assert all(person["email"] is None for person in member_people)

    assert member.get("/api/invitations").status_code == 403
    assert (
        member.post("/api/invitations", json={"name": "Bob", "role": "member"}).status_code == 403
    )
    assert member.patch(f"/api/people/{member_id}", json={"role": "owner"}).status_code == 403
    assert member.delete(f"/api/people/{member_id}").status_code == 403

    # Members can work in projects and tickets.
    project = member.post(
        "/api/projects",
        json={"name": "Lab", "short_name": "LAB", "goal": "Research", "kind": "both"},
    )
    assert project.status_code == 201


def test_invitation_token_is_hashed_and_handles_used_expired_and_cancelled(
    owner, server_app, clock
):
    created = owner.post("/api/invitations", json={"name": "Grace", "role": "member"})
    token = created.json()["token"]
    invitation_id = created.json()["id"]

    with transaction(server_app.state.engine) as connection:
        stored = connection.execute(text("SELECT token_hash FROM invitations")).scalar_one()
    assert stored != token
    assert len(stored) == 64

    # Cancel prevents opening or accepting.
    assert owner.delete(f"/api/invitations/{invitation_id}").status_code == 204
    anon = TestClient(server_app, base_url=PUBLIC_URL, client=("203.0.113.5", 1))
    assert anon.get(f"/api/invitations/open/{token}").status_code == 409
    assert (
        anon.post(
            f"/api/invitations/open/{token}",
            json={"email": "grace@lab.example", "password": PASSWORD},
        ).status_code
        == 409
    )

    # Used once.
    once = owner.post("/api/invitations", json={"name": "Margaret", "role": "member"}).json()
    assert (
        anon.post(
            f"/api/invitations/open/{once['token']}",
            json={"email": "margaret@lab.example", "password": PASSWORD},
        ).status_code
        == 201
    )
    assert anon.get(f"/api/invitations/open/{once['token']}").status_code == 409
    assert (
        anon.post(
            f"/api/invitations/open/{once['token']}",
            json={"email": "margaret2@lab.example", "password": PASSWORD},
        ).status_code
        == 409
    )

    # Expired after 7 days.
    expiring = owner.post("/api/invitations", json={"name": "Linus", "role": "member"}).json()
    clock.now += timedelta(days=7)
    assert anon.get(f"/api/invitations/open/{expiring['token']}").status_code == 409


def test_last_owner_cannot_be_demoted_or_removed(owner):
    owner_id = owner.get("/api/people").json()[0]["id"]

    demote = owner.patch(f"/api/people/{owner_id}", json={"role": "member"})
    assert demote.status_code == 409
    assert "last owner" in demote.json()["detail"]

    remove = owner.delete(f"/api/people/{owner_id}")
    assert remove.status_code == 409
    assert "last owner" in remove.json()["detail"]


def test_removing_a_signed_in_person_ends_session_and_keeps_history_name(owner, server_app):
    member_id, member = _invite_and_accept(owner, server_app, "Grace", "grace@lab.example")

    project = member.post(
        "/api/projects",
        json={"name": "Lab", "short_name": "LAB", "goal": "Research", "kind": "both"},
    ).json()
    ticket = member.post(
        f"/api/projects/{project['id']}/tickets",
        json={"title": "First task", "side": "engineering", "checks": ["Done"]},
    ).json()

    assert owner.delete(f"/api/people/{member_id}").status_code == 204
    assert member.get("/api/projects").status_code == 401

    shown = owner.get(f"/api/tickets/{ticket['id']}").json()
    assert shown["history"][0]["person_name"] == "Grace"


def test_personal_mode_refuses_people_and_invitation_routes(client):
    for method, path, body in [
        ("GET", "/api/people", None),
        ("PATCH", "/api/people/local-person", {"role": "member"}),
        ("DELETE", "/api/people/local-person", None),
        ("GET", "/api/invitations", None),
        ("POST", "/api/invitations", {"name": "Grace", "role": "member"}),
        ("DELETE", "/api/invitations/abc", None),
        ("GET", "/api/invitations/open/abc", None),
        ("POST", "/api/invitations/open/abc", {"email": "g@example.org", "password": PASSWORD}),
    ]:
        response = client.request(method, path, json=body)
        assert response.status_code == 409, f"{method} {path}: {response.text}"
        assert "APP_MODE=server" in response.json()["detail"]


def test_personal_mode_history_names_you(client):
    project = client.post(
        "/api/projects",
        json={"name": "Mine", "short_name": "MINE", "goal": "Solo", "kind": "both"},
    ).json()
    ticket = client.post(
        f"/api/projects/{project['id']}/tickets",
        json={"title": "Solo task", "side": "engineering", "checks": ["Done"]},
    ).json()
    shown = client.get(f"/api/tickets/{ticket['id']}").json()
    assert shown["history"][0]["person_name"] == "You"

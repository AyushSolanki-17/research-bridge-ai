import pytest

PROJECT = {
    "name": "Large Model",
    "short_name": "LDM",
    "goal": "Group tickets into epics.",
    "kind": "both",
}

ENGINEERING_PROJECT = {
    "name": "App",
    "short_name": "APP",
    "goal": "Engineering only.",
    "kind": "engineering",
}


@pytest.fixture
def project(client) -> dict:
    return client.post("/api/projects", json=PROJECT).json()


@pytest.fixture
def engineering_project(client) -> dict:
    return client.post("/api/projects", json=ENGINEERING_PROJECT).json()


def test_epic_states_numbering_outcomes_and_moving_tickets(client, project):
    e1 = client.post(
        f"/api/projects/{project['id']}/epics",
        json={"title": "First Epic", "goal": "Ship v1", "done_when": "All green"},
    ).json()
    e2 = client.post(
        f"/api/projects/{project['id']}/epics",
        json={"title": "Second Epic"},
    ).json()
    assert e1["number"] == "LDM-E1"
    assert e2["number"] == "LDM-E2"
    assert e1["state"] == "not_started"

    sprint = client.post(
        f"/api/projects/{project['id']}/sprints",
        json={"title": "Sprint 1"},
    ).json()
    ticket = client.post(
        f"/api/projects/{project['id']}/tickets",
        json={
            "title": "Do work",
            "description": "",
            "side": "research",
            "checks": ["pytest passes"],
            "sprint_id": sprint["id"],
        },
    ).json()

    # Assign ticket to e1
    ticket = client.patch(
        f"/api/tickets/{ticket['id']}",
        json={"epic_id": e1["id"], "version": ticket["version"]},
    ).json()
    assert client.get(f"/api/epics/{e1['id']}").json()["state"] == "not_started"

    # Link a decision to the ticket -> appears in outcomes (artifact omitted)
    decision = client.post(
        f"/api/projects/{project['id']}/decisions",
        json={"text": "Use small batch", "reason": "Fits memory."},
    ).json()
    client.post(
        f"/api/projects/{project['id']}/links",
        json={
            "from_kind": "decision",
            "from_id": decision["id"],
            "to_kind": "ticket",
            "to_id": ticket["id"],
        },
    )
    shown_e1 = client.get(f"/api/epics/{e1['id']}").json()
    assert "decision" in shown_e1["outcomes"]
    assert "artifact" not in shown_e1["outcomes"]
    assert shown_e1["tickets_by_sprint"][0]["sprint_title"] == "Sprint 1"

    # Move ticket to in_progress -> epic becomes in_progress
    moved = client.post(
        f"/api/tickets/{ticket['id']}/move",
        json={"to": "in_progress", "version": ticket["version"]},
    ).json()
    assert client.get(f"/api/epics/{e1['id']}").json()["state"] == "in_progress"

    # Move ticket to done -> epic becomes done
    review = client.post(
        f"/api/tickets/{ticket['id']}/move",
        json={"to": "review", "version": moved["version"]},
    ).json()
    done = client.post(
        f"/api/tickets/{ticket['id']}/move",
        json={"to": "done", "version": review["version"]},
    ).json()
    assert client.get(f"/api/epics/{e1['id']}").json()["state"] == "done"

    # Move ticket from e1 to e2
    client.patch(
        f"/api/tickets/{ticket['id']}",
        json={"epic_id": e2["id"], "version": done["version"]},
    )
    assert client.get(f"/api/epics/{e1['id']}").json()["state"] == "not_started"
    assert client.get(f"/api/epics/{e2['id']}").json()["state"] == "done"

    # Stopping requires a reason
    assert (
        client.patch(
            f"/api/epics/{e2['id']}",
            json={"stopped": True, "version": 1},
        ).status_code
        == 409
    )
    stopped = client.patch(
        f"/api/epics/{e2['id']}",
        json={"stopped": True, "stopped_reason": "Replaced by new plan.", "version": 1},
    )
    assert stopped.status_code == 200
    assert stopped.json()["state"] == "stopped"


def test_turning_epics_off_hides_them_and_refuses_create(client, project):
    epic = client.post(f"/api/projects/{project['id']}/epics", json={"title": "Keep me"}).json()
    client.patch(f"/api/projects/{project['id']}", json={"uses_epics": False})

    assert client.get(f"/api/projects/{project['id']}/epics").json() == []
    assert (
        client.post(f"/api/projects/{project['id']}/epics", json={"title": "No"}).status_code == 409
    )
    # Turning back on shows kept data
    client.patch(f"/api/projects/{project['id']}", json={"uses_epics": True})
    assert [e["id"] for e in client.get(f"/api/projects/{project['id']}/epics").json()] == [
        epic["id"]
    ]


def test_epics_work_on_engineering_projects(client, engineering_project):
    created = client.post(
        f"/api/projects/{engineering_project['id']}/epics",
        json={"title": "Backend Epic"},
    )
    assert created.status_code == 201
    assert created.json()["number"] == "APP-E1"


def test_another_organization_sees_and_changes_nothing(client, stranger, project):
    epic = client.post(f"/api/projects/{project['id']}/epics", json={"title": "Secret"}).json()
    assert stranger.get(f"/api/projects/{project['id']}/epics").status_code == 404
    assert (
        stranger.post(f"/api/projects/{project['id']}/epics", json={"title": "No"}).status_code
        == 404
    )
    assert stranger.get(f"/api/epics/{epic['id']}").status_code == 404
    assert (
        stranger.patch(f"/api/epics/{epic['id']}", json={"title": "No", "version": 1}).status_code
        == 404
    )

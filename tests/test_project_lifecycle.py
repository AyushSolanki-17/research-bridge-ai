import logging

from sqlalchemy import text

from research_bridge_server.projects.purge import purge_expired_projects
from research_bridge_server.projects.purge_repository import tables_of_projects

PROJECT = {
    "name": "Secret Study Name",
    "short_name": "SEC",
    "goal": "Test archiving, deleting and restoring.",
    "kind": "both",
}


def test_archive_hides_project_and_refuses_changes_but_allows_read(client):
    project = client.post("/api/projects", json=PROJECT).json()
    path = f"/api/projects/{project['id']}"

    archived = client.post(f"{path}/archive")
    assert archived.status_code == 200
    assert archived.json()["state"] == "archived"

    assert client.get("/api/projects").json() == []
    assert [p["id"] for p in client.get("/api/projects?state=archived").json()] == [project["id"]]
    assert client.get(path).status_code == 200
    assert client.patch(path, json={"goal": "New goal"}).status_code == 409

    unarchived = client.post(f"{path}/unarchive")
    assert unarchived.status_code == 200
    assert unarchived.json()["state"] == "active"
    assert client.patch(path, json={"goal": "New goal"}).status_code == 200


def test_delete_requires_short_name_and_allows_restore_until_day_30(app, client, clock, caplog):
    project = client.post("/api/projects", json=PROJECT).json()
    path = f"/api/projects/{project['id']}"
    # Add child records including immutable decision
    client.post(f"{path}/decisions", json={"text": "D1", "reason": "Because."})
    client.post(f"{path}/tickets", json={"title": "T1", "description": "", "side": "engineering"})

    wrong = client.request("DELETE", path, json={"short_name": "WRONG"})
    assert wrong.status_code == 409

    deleted = client.request("DELETE", path, json={"short_name": "SEC"})
    assert deleted.status_code == 200
    assert deleted.json()["state"] == "deleted"
    assert client.get("/api/projects").json() == []
    assert [p["id"] for p in client.get("/api/projects?state=deleted").json()] == [project["id"]]

    # Day 29: still restorable
    clock.pass_days(29)
    assert purge_expired_projects(app.state.engine, clock.now) == []
    restored = client.post(f"{path}/restore")
    assert restored.status_code == 200
    assert restored.json()["state"] == "active"

    # Delete again, advance to day 31: restore refused and purge deletes forever
    client.request("DELETE", path, json={"short_name": "SEC"})
    clock.pass_days(31)
    assert client.post(f"{path}/restore").status_code == 409

    with caplog.at_level(logging.INFO):
        purged = purge_expired_projects(app.state.engine, clock.now)
    assert purged == [project["id"]]
    assert project["id"] in caplog.text
    assert "Secret Study Name" not in caplog.text
    assert client.get(path).status_code == 404


def test_every_table_with_project_id_is_in_purge_list(app):
    with app.state.engine.connect() as connection:
        rows = connection.execute(
            text(
                "SELECT table_name FROM information_schema.columns "
                "WHERE table_schema = 'public' AND column_name = 'project_id'"
            )
        ).all()
    found = {row.table_name for row in rows}
    missing = found - {table.name for table in tables_of_projects()}
    assert not missing, f"Tables with project_id that a purge would forget: {sorted(missing)}"


def test_another_organization_cannot_archive_delete_or_restore(client, stranger):
    project = client.post("/api/projects", json=PROJECT).json()
    path = f"/api/projects/{project['id']}"

    assert stranger.post(f"{path}/archive").status_code == 404
    assert stranger.post(f"{path}/unarchive").status_code == 404
    assert stranger.request("DELETE", path, json={"short_name": "SEC"}).status_code == 404
    assert stranger.post(f"{path}/restore").status_code == 404

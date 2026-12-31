import pytest

RESEARCH_BRIDGE = {
    "name": "Research Bridge",
    "short_name": "RB",
    "goal": "One place for research and engineering.",
    "kind": "both",
}


@pytest.fixture
def project(client) -> dict:
    return client.post("/api/projects", json=RESEARCH_BRIDGE).json()


def add_milestone(client, project, name, due_on=None) -> dict:
    """Returns the milestone, which the answer lists inside its project."""
    path = f"/api/projects/{project['id']}/milestones"
    answer = client.post(path, json={"name": name, "due_on": due_on}).json()
    return next(entry for entry in answer["milestones"] if entry["name"] == name)


def next_deadline(client, project) -> str | None:
    deadline = client.get(f"/api/projects/{project['id']}").json()["next_deadline"]
    return deadline["name"] if deadline else None


def test_a_new_project_is_saved_and_listed(client, project):
    assert project["parts"] == ["research", "engineering"]
    assert project["next_deadline"] is None
    assert {name: project[name] for name in RESEARCH_BRIDGE} == RESEARCH_BRIDGE
    assert client.get(f"/api/projects/{project['id']}").json() == project
    assert client.get("/api/projects").json() == [project]


def test_projects_are_listed_by_name(client, project):
    client.post("/api/projects", json={**RESEARCH_BRIDGE, "name": "a paper", "short_name": "AP"})

    assert [entry["short_name"] for entry in client.get("/api/projects").json()] == ["AP", "RB"]


@pytest.mark.parametrize(
    ("kind", "parts"), [("engineering", ["engineering"]), ("research", ["research"])]
)
def test_the_kind_changes_which_parts_are_shown_and_back(client, project, kind, parts):
    path = f"/api/projects/{project['id']}"

    assert client.patch(path, json={"kind": kind}).json()["parts"] == parts
    assert client.patch(path, json={"kind": "both"}).json() == project


def test_only_the_sent_fields_change(client, project):
    changed = client.patch(f"/api/projects/{project['id']}", json={"goal": " Finish it. "}).json()

    assert changed == {**project, "goal": "Finish it."}


@pytest.mark.parametrize(
    "wrong",
    [
        {"name": ""},
        {"name": "   "},
        {"name": "x" * 201},
        {"goal": ""},
        {"goal": "x" * 5001},
        {"goal": None},
        {"kind": "art"},
        {"short_name": "R"},
        {"short_name": "TOOLNG"},
        {"short_name": "rb"},
        {"short_name": "RB\n"},
        {"colour": "red"},
        {"name": "nul \x00"},
    ],
)
def test_wrong_input_is_refused(client, wrong):
    response = client.post("/api/projects", json={**RESEARCH_BRIDGE, **wrong})

    assert response.status_code == 422
    assert client.get("/api/projects").json() == []


def test_a_used_short_name_is_refused(client, project):
    response = client.post("/api/projects", json={**RESEARCH_BRIDGE, "name": "Another"})

    assert response.status_code == 409
    assert "short name RB" in response.json()["detail"]


def test_the_short_name_never_changes(client, project):
    response = client.patch(f"/api/projects/{project['id']}", json={"short_name": "NEW"})

    assert response.status_code == 422


def test_the_next_deadline_is_the_earliest_unfinished_milestone(client, project):
    add_milestone(client, project, "Undated")
    assert next_deadline(client, project) is None

    add_milestone(client, project, "Later", "2027-03-01")
    first = add_milestone(client, project, "First", "2027-01-01")
    assert next_deadline(client, project) == "First"

    client.patch(f"/api/projects/{project['id']}/milestones/{first['id']}", json={"done": True})
    assert next_deadline(client, project) == "Later"


def test_an_overdue_milestone_stays_the_next_deadline(client, project, clock):
    add_milestone(client, project, "Today", "2026-12-22")
    assert client.get("/api/projects").json()[0]["next_deadline"]["is_overdue"] is False

    clock.pass_days(1)
    add_milestone(client, project, "Later", "2027-03-01")

    deadline = client.get("/api/projects").json()[0]["next_deadline"]
    assert (deadline["name"], deadline["is_overdue"]) == ("Today", True)


def test_a_milestone_can_be_changed_finished_and_reopened(client, project, clock):
    milestone = add_milestone(client, project, "Draft", "2027-01-01")
    path = f"/api/projects/{project['id']}/milestones/{milestone['id']}"

    [renamed] = client.patch(path, json={"name": "First draft"}).json()["milestones"]
    assert renamed == {**milestone, "name": "First draft"}
    [undated] = client.patch(path, json={"due_on": None}).json()["milestones"]
    assert undated["due_on"] is None

    [done] = client.patch(path, json={"done": True}).json()["milestones"]
    clock.pass_days(1)
    [done_again] = client.patch(path, json={"done": True}).json()["milestones"]
    assert done["done_at"] == done_again["done_at"] == "2026-12-22T12:00:00Z"
    assert client.patch(path, json={"done": False}).json()["milestones"][0]["done_at"] is None

    assert client.delete(path).json()["milestones"] == []
    assert client.delete(path).status_code == 404


def test_a_milestone_is_found_only_in_its_own_project(client, project):
    milestone = add_milestone(client, project, "Draft")
    other = client.post("/api/projects", json={**RESEARCH_BRIDGE, "short_name": "AP"}).json()

    path = f"/api/projects/{other['id']}/milestones/{milestone['id']}"

    assert client.patch(path, json={"done": True}).status_code == 404


def test_another_organization_sees_and_changes_nothing(client, stranger, project):
    milestone = add_milestone(client, project, "Draft")
    path = f"/api/projects/{project['id']}"
    before = client.get(path).json()

    assert stranger.get("/api/projects").json() == []
    assert stranger.get(path).status_code == 404
    assert stranger.patch(path, json={"name": "Taken"}).status_code == 404
    assert stranger.post(f"{path}/milestones", json={"name": "Taken"}).status_code == 404
    milestone_path = f"{path}/milestones/{milestone['id']}"
    assert stranger.patch(milestone_path, json={"done": True}).status_code == 404
    assert stranger.delete(milestone_path).status_code == 404
    assert client.get(path).json() == before


def test_two_organizations_can_use_the_same_short_name(stranger, project):
    assert stranger.post("/api/projects", json=RESEARCH_BRIDGE).status_code == 201

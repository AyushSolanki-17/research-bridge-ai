import pytest
from work import Work


@pytest.fixture
def work(client) -> Work:
    return Work(client)


def test_a_sprint_splits_into_nearly_equal_parts_for_8_9_and_17_tickets(work, client):
    for count, expected in [(8, [8]), (9, [5, 4]), (17, [6, 6, 5])]:
        sprint = work.add_sprint(f"Sprint {count}")
        for index in range(count):
            work.add(f"Task {index}", sprint_id=sprint["id"])
        started = client.post(f"/api/sprints/{sprint['id']}/start")
        assert started.status_code == 200
        body = started.json()
        assert body["plan_state"] == "active"
        assert body["started_at"] is not None
        assert [len(part["ticket_ids"]) for part in body["parts"]] == expected
        assert [part["number"] for part in body["parts"]] == list(range(1, len(expected) + 1))

    # A late addition joins the smallest existing part without re-splitting.
    work.add("Late addition", sprint_id=sprint["id"])
    after = client.get(f"/api/sprints/{sprint['id']}").json()
    assert [len(part["ticket_ids"]) for part in after["parts"]] == [6, 6, 6]


def test_several_sprints_can_be_active_and_without_dates(work, client):
    one = client.post(f"{work.path}/sprints", json={"title": "One"}).json()
    two = client.post(f"{work.path}/sprints", json={"title": "Two"}).json()
    assert one["start_date"] is None
    assert one["end_date"] is None
    assert one["plan_state"] == "planned"

    assert client.post(f"/api/sprints/{one['id']}/start").json()["plan_state"] == "active"
    assert client.post(f"/api/sprints/{two['id']}/start").json()["plan_state"] == "active"

    bad = client.post(
        f"{work.path}/sprints",
        json={"title": "Backwards", "start_date": "2027-02-10", "end_date": "2027-02-01"},
    )
    assert bad.status_code == 422


def test_finishing_moves_unfinished_tickets_and_reports_counts(work, client):
    source = work.add_sprint("Current")
    target = work.add_sprint("Next")
    done_ticket = work.add("Done one", sprint_id=source["id"])
    open_ticket = work.add("Open one", sprint_id=source["id"])
    work.finish(done_ticket)

    before = client.get(f"/api/sprints/{source['id']}").json()
    assert before["counts"] == {"todo": 1, "in_progress": 0, "review": 0, "done": 1}

    finished = client.post(
        f"/api/sprints/{source['id']}/finish", json={"move_unfinished_to": target["id"]}
    )
    assert finished.status_code == 200
    assert finished.json()["plan_state"] == "finished"
    assert client.get(f"/api/tickets/{done_ticket['id']}").json()["sprint"]["id"] == source["id"]
    assert client.get(f"/api/tickets/{open_ticket['id']}").json()["sprint"]["id"] == target["id"]

    # Finishing to backlog moves unfinished tickets to sprint = None.
    second = work.add_sprint("Second")
    loose = work.add("To backlog", sprint_id=second["id"])
    assert (
        client.post(
            f"/api/sprints/{second['id']}/finish", json={"move_unfinished_to": "backlog"}
        ).status_code
        == 200
    )
    assert client.get(f"/api/tickets/{loose['id']}").json()["sprint"] is None

    # A finished sprint cannot start again.
    assert client.post(f"/api/sprints/{source['id']}/start").status_code == 409


def test_finishing_is_refused_while_an_agent_works_on_a_ticket(work, client):
    sprint = work.add_sprint("Agent sprint")
    ticket = work.add("Busy ticket", sprint_id=sprint["id"])
    created = client.post(f"{work.path}/tasks", json={"ticket_id": ticket["id"]}).json()
    task_id = created[0]["id"]
    conn_resp = client.post(
        "/api/agents/connections",
        json={"name": "bot", "project_ids": [work.id], "expires_at": "2028-01-01T00:00:00Z"},
    )
    assert conn_resp.status_code == 201, conn_resp.text
    conn = conn_resp.json()
    from datetime import UTC, datetime

    from research_bridge_server.agent_connections.models import AgentCaller
    from research_bridge_server.agent_tasks.dependencies import build_agent_task_services
    from research_bridge_server.database.engine import transaction

    with transaction(client.app.state.engine) as db:
        person = client.app.state.accounts.person
        caller = AgentCaller(
            person=person,
            connection_id=conn["id"],
            allowed_project_ids=frozenset({work.id}),
        )
        services = build_agent_task_services(db, caller, datetime.now(UTC))
        services.work.take(task_id, agent="Bot", model="Model-1")

    # Agent taking the ticket started the planned sprint automatically.
    assert client.get(f"/api/sprints/{sprint['id']}").json()["plan_state"] == "active"

    refused = client.post(
        f"/api/sprints/{sprint['id']}/finish", json={"move_unfinished_to": "backlog"}
    )
    assert refused.status_code == 409


def test_timeline_orders_sprints_milestones_and_paper_deadlines(work, client):
    sprint = client.post(
        f"{work.path}/sprints",
        json={"title": "Sprint A", "start_date": "2027-03-01", "end_date": "2027-03-14"},
    ).json()
    work.add_sprint("Undated sprint")
    assert (
        client.post(
            f"{work.path}/milestones",
            json={"name": "Milestone 1", "due_on": "2027-02-10"},
        ).status_code
        == 201
    )
    paper = client.post(
        f"{work.path}/manuscripts",
        json={"title": "Paper X", "venue": "Conf", "deadline": "2027-02-15"},
    ).json()
    assert paper["deadline"] == "2027-02-15"

    timeline = client.get(f"{work.path}/timeline").json()
    assert [(item["kind"], item["title"], item["date"]) for item in timeline] == [
        ("milestone", "Milestone 1", "2027-02-10"),
        ("paper_deadline", "Paper X", "2027-02-15"),
        ("sprint", "Sprint A", "2027-03-01"),
    ]
    assert timeline[2]["id"] == sprint["id"]
    assert timeline[2]["end_date"] == "2027-03-14"


def test_another_organization_cannot_start_finish_or_read_timeline(work, client, stranger):
    sprint = work.add_sprint("Secret")
    assert stranger.post(f"/api/sprints/{sprint['id']}/start").status_code == 404
    assert (
        stranger.post(
            f"/api/sprints/{sprint['id']}/finish", json={"move_unfinished_to": "backlog"}
        ).status_code
        == 404
    )
    assert stranger.get(f"{work.path}/timeline").status_code == 404


def test_finishing_records_history_on_moved_tickets_and_blocks_adding_to_finished_sprint(
    work, client
):
    sprint = work.add_sprint("Old Sprint")
    ticket = work.add("Moved task", sprint_id=sprint["id"])
    assert (
        client.post(
            f"/api/sprints/{sprint['id']}/finish", json={"move_unfinished_to": "backlog"}
        ).status_code
        == 200
    )
    history = client.get(f"/api/tickets/{ticket['id']}").json()["history"]
    assert any("Old Sprint" in line["text"] and "backlog" in line["text"] for line in history)

    # Cannot add a new ticket to a finished sprint.
    refused = client.post(
        f"{work.path}/tickets",
        json={
            "title": "Too late",
            "side": "engineering",
            "checks": ["ok"],
            "sprint_id": sprint["id"],
        },
    )
    assert refused.status_code == 409


def test_late_added_ticket_and_empty_started_sprint_get_assigned_a_part(work, client):
    empty = work.add_sprint("Empty start")
    started = client.post(f"/api/sprints/{empty['id']}/start").json()
    assert started["parts"] == []
    first = work.add("First after start", sprint_id=empty["id"])
    after = client.get(f"/api/sprints/{empty['id']}").json()
    assert len(after["parts"]) == 1
    assert first["id"] in after["parts"][0]["ticket_ids"]

    # 9 tickets split 5+4; 10th goes into the smaller part (part 2 -> 5+5).
    nine = work.add_sprint("Nine")
    for idx in range(9):
        work.add(f"T{idx}", sprint_id=nine["id"])
    client.post(f"/api/sprints/{nine['id']}/start")
    tenth = work.add("T9", sprint_id=nine["id"])
    parts = client.get(f"/api/sprints/{nine['id']}").json()["parts"]
    assert [len(p["ticket_ids"]) for p in parts] == [5, 5]
    assert tenth["id"] in parts[1]["ticket_ids"]


def test_unfinished_tickets_cannot_move_into_a_finished_sprint(work, client):
    old = work.add_sprint("Old")
    assert (
        client.post(
            f"/api/sprints/{old['id']}/finish", json={"move_unfinished_to": "backlog"}
        ).status_code
        == 200
    )
    current = work.add_sprint("Current")
    ticket = work.add("Open one", sprint_id=current["id"])

    refused = client.post(
        f"/api/sprints/{current['id']}/finish", json={"move_unfinished_to": old["id"]}
    )

    assert refused.status_code == 409
    assert client.get(f"/api/tickets/{ticket['id']}").json()["sprint"]["id"] == current["id"]


def test_tickets_moved_into_an_active_sprint_get_a_part(work, client):
    old = work.add_sprint("Old")
    current = work.add_sprint("Current")
    ticket = work.add("Carried over", sprint_id=old["id"])
    client.post(f"/api/sprints/{current['id']}/start")

    client.post(f"/api/sprints/{old['id']}/finish", json={"move_unfinished_to": current["id"]})

    parts = client.get(f"/api/sprints/{current['id']}").json()["parts"]
    assert [part["ticket_ids"] for part in parts] == [[ticket["id"]]]

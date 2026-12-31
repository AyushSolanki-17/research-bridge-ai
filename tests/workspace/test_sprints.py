import pytest
from work import Work


@pytest.fixture
def work(client) -> Work:
    return Work(client)


def add_ticket(work, sprint, *needs) -> dict:
    return work.add(sprint_id=sprint["id"], needs=[ticket["id"] for ticket in needs])


def statuses(work) -> dict[str, str]:
    return {title: sprint["status"] for title, sprint in work.sprints().items()}


def test_a_finished_sprint_frees_the_two_that_waited_for_it(work):
    base, left, right, last = (work.add_sprint(name) for name in ("Base", "Left", "Right", "Last"))
    first = add_ticket(work, base)
    second = add_ticket(work, base, first)
    left_ticket = add_ticket(work, left, second)
    right_ticket = add_ticket(work, right, second)
    add_ticket(work, last, left_ticket, right_ticket)

    waiting = {"Left": "waiting", "Right": "waiting", "Last": "waiting"}
    assert statuses(work) == {"Base": "ready", **waiting}
    assert work.sprints()["Last"]["waiting_for"] == ["Left", "Right"]
    assert [sprint["column"] for sprint in work.sprints().values()] == [0, 1, 1, 2]

    work.finish(first)
    assert statuses(work) == {"Base": "started", **waiting}
    work.finish(second)

    freed = {"Base": "done", "Left": "ready", "Right": "ready", "Last": "waiting"}
    assert statuses(work) == freed
    assert work.sprints()["Left"]["needs"] == [base["id"]]
    assert [sprint["column"] for sprint in work.sprints().values()] == [0, 1, 1, 2]


def test_a_sprint_can_wait_for_a_ticket_without_a_sprint(work):
    sprint = work.add_sprint("Sprint")
    needed = work.add("Loose end")
    add_ticket(work, sprint, needed)

    assert work.sprints()["Sprint"]["waiting_for"] == [f"{needed['key']} Loose end"]


def test_a_sprint_without_tickets_is_ready(work):
    sprint = work.add_sprint("Empty")

    assert (sprint["status"], sprint["ticket_count"], sprint["column"]) == ("ready", 0, 0)


def test_sprints_that_would_wait_for_each_other_are_refused(work, client):
    one, two = work.add_sprint("One"), work.add_sprint("Two")
    in_one = add_ticket(work, one)
    in_two = add_ticket(work, two, in_one)

    new = {"title": "New", "side": "shared", "sprint_id": one["id"], "needs": [in_two["id"]]}
    refused = client.post(f"{work.path}/tickets", json=new)
    assert refused.status_code == 409
    assert "sprints would wait for each other" in refused.json()["detail"]

    loose = work.add(needs=[in_two["id"]])
    assert work.change(loose, sprint_id=one["id"]).status_code == 409


def test_hidden_tickets_do_not_count(work):
    papers, code = work.add_sprint("Papers"), work.add_sprint("Code")
    paper = work.add(side="research", sprint_id=papers["id"])
    add_ticket(work, code, paper)
    assert statuses(work)["Code"] == "waiting"

    work.turn_to("engineering")

    assert statuses(work) == {"Papers": "ready", "Code": "ready"}
    assert work.sprints()["Papers"]["ticket_count"] == 0


def test_a_sprint_is_changed_and_moved(work, client):
    one, _, three = (work.add_sprint(name) for name in ("One", "Two", "Three"))

    path = f"/api/sprints/{three['id']}"
    changed = client.patch(path, json={"title": "First", "goal": "Start", "order": 1}).json()
    assert (changed["title"], changed["goal"], changed["order"]) == ("First", "Start", 1)
    assert list(work.sprints()) == ["First", "One", "Two"]

    client.patch(f"/api/sprints/{one['id']}", json={"order": 99})
    assert list(work.sprints()) == ["First", "Two", "One"]
    assert [sprint["order"] for sprint in work.sprints().values()] == [1, 2, 3]
    assert client.patch(path, json={"order": 0}).status_code == 422


def test_another_organization_sees_and_changes_nothing(work, client, stranger):
    sprint = work.add_sprint("Ours")
    path = f"/api/sprints/{sprint['id']}"

    answers = [
        stranger.get(f"{work.path}/sprints"),
        stranger.post(f"{work.path}/sprints", json={"title": "Mine"}),
        stranger.get(path),
        stranger.patch(path, json={"title": "Mine"}),
    ]

    assert [answer.status_code for answer in answers] == [404] * 4
    assert client.get(path).json() == sprint

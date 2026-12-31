import ast
import threading
from pathlib import Path

import pytest
from local_database import run_sql
from sqlalchemy.exc import DBAPIError
from work import Work

import research_bridge_server.tickets

STATES = ["todo", "in_progress", "review", "done"]


@pytest.fixture
def work(client) -> Work:
    return Work(client)


def detail(response) -> str:
    return response.json()["detail"]


def run_together(actions) -> None:
    """Start every action at the same moment, each in its own thread."""
    start = threading.Barrier(len(actions))

    def run(action) -> None:
        start.wait()
        action()

    threads = [threading.Thread(target=run, args=(action,)) for action in actions]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()


def test_a_new_ticket_has_a_number_and_waits_in_to_do(work):
    first = work.add("First")
    second = work.add("Second", side="shared", checks=[])

    assert [first["key"], second["key"]] == [f"{work.short_name}-1", f"{work.short_name}-2"]
    assert (first["state"], first["priority"], first["reason"]) == ("todo", "normal", "")
    assert (first["can_start"], second["can_start"]) == (True, False)
    assert work.titles() == ["First", "Second"]


@pytest.mark.parametrize("start", STATES)
@pytest.mark.parametrize("to", STATES)
def test_a_ticket_moves_one_step_at_a_time(work, start, to):
    ticket = work.add()
    work.move_through(ticket, *STATES[1 : STATES.index(start) + 1])
    distance = abs(STATES.index(start) - STATES.index(to))

    response = work.move(ticket, to)

    # The same state is a new place in the column, not a step.
    assert response.status_code == (200 if distance <= 1 else 409)
    assert work.show(ticket)["state"] == (to if distance <= 1 else start)


def test_a_ticket_without_a_check_cannot_start(work):
    ticket = work.add(checks=[])
    assert "Add at least one check" in detail(work.move(ticket, "in_progress"))

    work.change(ticket, checks=["It works"])

    assert work.move(ticket, "in_progress").status_code == 200
    assert work.change(ticket, checks=[]).status_code == 409


def test_a_blocked_ticket_cannot_start_until_it_is_unblocked(work):
    ticket = work.add()
    blocked = work.block(ticket).json()
    assert blocked["block"]["note"] == "Waits for the publisher"
    assert blocked["can_start"] is False
    assert "blocked" in detail(work.move(ticket, "in_progress"))

    assert work.unblock(ticket).json()["can_start"] is True

    assert work.unblock(ticket).status_code == 409
    assert work.move(ticket, "in_progress").status_code == 200


def test_done_and_blocked_exclude_each_other(work):
    ticket = work.add()
    work.move_through(ticket, "in_progress", "review")
    work.block(ticket)
    assert work.move(ticket, "done").status_code == 409

    work.unblock(ticket)
    work.move_through(ticket, "done")

    assert work.block(ticket).status_code == 409


def test_a_ticket_waits_until_everything_it_needs_is_done(work):
    needed = work.add("Needed")
    ticket = work.add("Next", needs=[needed["id"]])
    assert ticket["can_start"] is False
    assert f"needs {needed['key']}" in detail(work.move(ticket, "in_progress"))

    work.move_through(needed, "in_progress", "review")
    assert work.move(ticket, "in_progress").status_code == 409
    work.move_through(needed, "done")

    assert work.show(ticket)["can_start"] is True
    assert work.move(ticket, "in_progress").status_code == 200


def test_circles_of_needs_are_refused(work):
    one = work.add("One")
    two = work.add("Two", needs=[one["id"]])
    three = work.add("Three", needs=[two["id"]])

    refused = work.change(one, needs=[three["id"]])

    assert refused.status_code == 409
    assert f"{two['key']} needs {one['key']}" in detail(refused)
    assert work.change(one, needs=[one["id"]]).status_code == 409
    assert work.show(one)["needs"] == []


def test_subtasks_have_one_level(work):
    parent = work.add("Parent")
    child = work.add("Child", parent_id=parent["id"])
    other = work.add("Other")

    assert [entry["title"] for entry in work.show(parent)["subtasks"]] == ["Child"]
    assert work.show(child)["parent"]["key"] == parent["key"]
    assert work.change(other, parent_id=child["id"]).status_code == 409
    assert work.change(parent, parent_id=other["id"]).status_code == 409
    assert work.change(other, parent_id=other["id"]).status_code == 409
    assert work.change(child, parent_id=None).json()["parent"] is None


def test_links_to_another_project_are_refused(work, client):
    ticket = work.add()
    elsewhere = Work(client)
    other = elsewhere.add()
    sprint = elsewhere.add_sprint("Elsewhere")

    for wrong in (
        {"needs": [other["id"]]},
        {"parent_id": other["id"]},
        {"sprint_id": sprint["id"]},
        {"needs": ["nothing"]},
    ):
        assert work.change(ticket, **wrong).status_code == 422


@pytest.mark.parametrize("link", ["parent_id", "sprint_id"])
def test_an_empty_id_is_refused_as_a_link(work, link):
    ticket = work.add()
    new = {"title": "Next", "side": "engineering", link: ""}
    assert work.client.post(f"{work.path}/tickets", json=new).status_code == 422
    assert work.change(ticket, **{link: ""}).status_code == 422


def test_an_old_version_is_refused_and_nothing_is_lost(work, client):
    ticket = work.add()
    path = f"/api/tickets/{ticket['id']}"
    old = {"version": ticket["version"]}
    work.change(ticket, title="New title")

    answers = [
        client.patch(path, json={**old, "title": "Mine"}),
        client.post(f"{path}/move", json={**old, "to": "in_progress"}),
        client.post(f"{path}/block", json={**old, "note": "Mine"}),
        client.delete(f"{path}/block", params=old),
    ]

    assert [answer.status_code for answer in answers] == [409] * 4
    assert "changed meanwhile" in detail(answers[0])
    assert work.show(ticket)["title"] == "New title"


def test_of_two_changes_at_once_only_one_is_saved(work, client):
    ticket = work.add()
    answers = []

    def rename(title: str) -> None:
        body = {"version": ticket["version"], "title": title}
        answers.append(client.patch(f"/api/tickets/{ticket['id']}", json=body))

    run_together([lambda: rename("One"), lambda: rename("Two")])

    assert sorted(answer.status_code for answer in answers) == [200, 409]


def test_tickets_added_at_once_get_different_numbers(work, client):
    run_together([work.add] * 8)

    keys = {ticket["key"] for ticket in client.get(f"{work.path}/tickets").json()}
    assert keys == {f"{work.short_name}-{number}" for number in range(1, 9)}


def test_a_ticket_goes_exactly_where_it_is_put(work):
    one, two, three = (work.add(title) for title in ("One", "Two", "Three"))

    work.move(three, "todo", before=one)
    assert work.titles() == ["Three", "One", "Two"]
    work.move(three, "todo", before=two)
    assert work.titles() == ["One", "Three", "Two"]
    work.move(one, "todo")
    assert work.titles() == ["Three", "Two", "One"]

    work.move(two, "in_progress")
    work.move(one, "in_progress", before=two)
    assert work.titles(state="in_progress") == ["One", "Two"]


def test_a_place_that_does_not_exist_any_more_is_refused(work):
    one, two = work.add("One"), work.add("Two")
    work.move(two, "in_progress")

    assert "Load the board again" in detail(work.move(one, "todo", before=two))
    assert work.move(one, "todo", before=one).status_code == 409


def test_the_filters_can_be_combined(work, client):
    sprint = work.add_sprint("First sprint")
    work.add("Code", sprint_id=sprint["id"])
    work.add("Paper", side="research")
    work.add("Unready", checks=[])
    started = work.add("Started")
    work.move(started, "in_progress")

    assert work.titles(side="research") == ["Paper"]
    assert work.titles(state="in_progress") == ["Started"]
    assert work.titles(sprint=sprint["id"]) == ["Code"]
    assert work.titles(can_start=True) == ["Code", "Paper"]
    assert set(work.titles(side="engineering", can_start=False)) == {"Unready", "Started"}
    assert client.get(f"{work.path}/tickets?side=art").status_code == 422


def test_the_history_keeps_every_change_in_words(work):
    needed = work.add("Needed")
    ticket = work.add("Draft")
    work.change(ticket, title="Final", needs=[needed["id"]], priority="high")
    work.change(ticket, title="Final")
    work.change(ticket, needs=[])
    work.move(ticket, "in_progress")
    work.block(ticket)

    history = work.show(ticket)["history"]

    assert [line["text"] for line in history] == [
        "Blocked: Waits for the publisher",
        "Moved from To do to In progress",
        "Changed needs",
        "Changed title, priority, needs",
        "Created",
    ]
    assert history[3]["changes"][2] == {"field": "needs", "before": [], "after": [needed["key"]]}
    assert {line["person_id"] for line in history} == {"person"}


@pytest.mark.parametrize(
    "statement",
    [
        "UPDATE ticket_history SET text = ''",
        "DELETE FROM ticket_history",
        "TRUNCATE ticket_history",
    ],
)
def test_the_database_refuses_to_change_history(work, product_database, statement):
    work.add()

    with pytest.raises(DBAPIError, match="never changed or deleted"):
        run_sql(product_database, statement)


def test_a_part_that_is_off_hides_its_tickets_and_refuses_new_ones(work, client):
    paper = work.add("Paper", side="research", reason="It is new")
    work.add("Shared", side="shared")
    work.turn_to("engineering")

    assert work.titles() == ["Shared"]
    new = {"title": "New", "side": "research"}
    assert client.post(f"{work.path}/tickets", json=new).status_code == 409
    assert "Research is turned off" in detail(client.get(f"/api/tickets/{paper['id']}"))
    move = {"to": "in_progress", "version": 1}
    assert client.post(f"/api/tickets/{paper['id']}/move", json=move).status_code == 409

    work.turn_to("both")

    assert work.titles() == ["Paper", "Shared"]
    assert work.show(paper)["reason"] == "It is new"


def test_engineering_does_not_wait_for_hidden_research(work):
    paper = work.add("Paper", side="research")
    code = work.add("Code", needs=[paper["id"]], parent_id=paper["id"])
    work.turn_to("engineering")

    assert work.show(code)["needs"] == []
    assert work.show(code)["parent"] is None
    assert work.show(code)["can_start"] is True
    work.change(code, title="Better code", needs=[], parent_id=None)

    work.turn_to("both")
    kept = work.show(code)
    assert [need["title"] for need in kept["needs"]] == ["Paper"]
    assert kept["parent"]["title"] == "Paper"
    assert kept["can_start"] is False


def test_a_ticket_cannot_change_to_a_part_that_is_off(client):
    work = Work(client, kind="research")
    ticket = work.add(side="research")

    assert work.change(ticket, side="engineering").status_code == 409


def test_another_organization_sees_and_changes_nothing(work, stranger):
    ticket = work.add()
    path = f"/api/tickets/{ticket['id']}"
    version = {"version": ticket["version"]}

    answers = [
        stranger.get(f"{work.path}/tickets"),
        stranger.post(f"{work.path}/tickets", json={"title": "Mine", "side": "shared"}),
        stranger.get(path),
        stranger.patch(path, json={**version, "title": "Mine"}),
        stranger.post(f"{path}/move", json={**version, "to": "in_progress"}),
        stranger.post(f"{path}/block", json={**version, "note": "Mine"}),
        stranger.delete(f"{path}/block", params=version),
    ]

    assert [answer.status_code for answer in answers] == [404] * len(answers)
    own = Work(stranger)
    assert own.change(own.add(), needs=[ticket["id"]]).status_code == 422
    assert work.show(ticket)["version"] == ticket["version"]


def test_tickets_import_only_shared_basics():
    """Engineering must work without research, so this area may not grow a link to it."""
    allowed = {"accounts", "change_history", "core", "projects", "sprints", "tickets"}
    allowed_tables = {"change_history", "comments", "epics", "sprints", "tickets"}
    folder = Path(research_bridge_server.tickets.__file__).parent
    imported = {
        node.module.removeprefix("research_bridge_server.")
        for file in folder.glob("*.py")
        for node in ast.walk(ast.parse(file.read_text()))
        if isinstance(node, ast.ImportFrom) and node.module.startswith("research_bridge_server.")
    }
    tables = {name for name in imported if name.startswith("database.tables.")}

    assert {name.split(".")[0] for name in imported - tables} <= allowed
    assert {name.removeprefix("database.tables.") for name in tables} <= allowed_tables

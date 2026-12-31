import pytest
from work import Work


@pytest.fixture
def work(client) -> Work:
    return Work(client)


def home(client) -> dict:
    response = client.get("/api/home")
    assert response.status_code == 200, response.text
    return response.json()


def titles(items) -> list[str]:
    """Titles without the ticket's key."""
    return [item["title"].split(" ", 1)[1] for item in items]


def add_milestone(work, name, due_on=None) -> str:
    project = work.client.post(
        f"{work.path}/milestones", json={"name": name, "due_on": due_on}
    ).json()
    return next(entry["id"] for entry in project["milestones"] if entry["name"] == name)


def test_a_new_product_has_an_empty_home_page(client):
    assert home(client) == {"needs_decision": [], "blocked": [], "due": [], "recent": []}


def test_tickets_in_review_need_a_decision_oldest_first(work, client, clock):
    other = Work(client)
    second, first = work.add("Second"), other.add("First")
    other.move_through(first, "in_progress", "review")
    clock.pass_days(1)
    work.move_through(second, "in_progress", "review")
    work.move(work.add("Only started"), "in_progress")
    # A later edit must not move it down the list.
    assert other.change(first, priority="high").status_code == 200

    items = home(client)["needs_decision"]

    assert titles(items) == ["First", "Second"]
    assert items[0] == {
        "kind": "review",
        "project": {"id": other.id, "short_name": other.short_name, "name": "Work"},
        "title": f"{first['key']} First",
        "text": "Ready for your review",
        "date": work.show(first)["state_since"],
        "ticket_id": first["id"],
    }
    work.move(second, "done")
    assert titles(home(client)["needs_decision"]) == ["First"]


def test_blocked_shows_the_note_but_not_tickets_that_only_wait(work, client, clock):
    later, sooner = work.add("Later"), work.add("Sooner")
    work.block(sooner, note="No access to the data")
    clock.pass_days(1)
    work.block(later)
    work.add("Waits", needs=[sooner["id"]])

    items = home(client)["blocked"]

    assert titles(items) == ["Sooner", "Later"]
    assert items[0]["text"] == "No access to the data"
    work.unblock(sooner)
    assert titles(home(client)["blocked"]) == ["Later"]


def test_due_shows_overdue_milestones_first_and_two_weeks_ahead(work, client):
    add_milestone(work, "Last day", "2027-01-05")
    add_milestone(work, "Too far", "2027-01-06")
    add_milestone(work, "Undated")
    add_milestone(work, "Tomorrow", "2026-12-23")
    add_milestone(work, "Today", "2026-12-22")
    add_milestone(Work(client), "Overdue", "2026-12-20")
    finished = add_milestone(work, "Finished", "2026-12-21")
    client.patch(f"{work.path}/milestones/{finished}", json={"done": True})

    items = home(client)["due"]

    assert [(item["title"], item["text"]) for item in items] == [
        ("Overdue", "Overdue by 2 days"),
        ("Today", "Due today"),
        ("Tomorrow", "Due in 1 day"),
        ("Last day", "Due in 14 days"),
    ]
    assert items[1]["date"] == "2026-12-22"
    assert items[1]["ticket_id"] is None
    assert items[1]["project"]["id"] == work.id


def test_recent_shows_the_last_twenty_changes_without_new_places(work, client):
    first = work.add("First")
    for number in range(20):
        work.add(f"Number {number}")
    work.move(first, "in_progress")
    work.move(first, "in_progress")
    work.add_sprint("Not a ticket")

    items = home(client)["recent"]

    assert len(items) == 20
    assert items[0]["text"] == "Moved from To do to In progress"
    assert titles(items)[:3] == ["First", "Number 19", "Number 18"]


def test_a_part_that_is_off_is_left_out_of_every_list(work, client):
    paper = work.add("Paper", side="research")
    work.move_through(paper, "in_progress", "review")
    work.block(paper)
    code = work.add("Code")
    work.turn_to("engineering")

    hidden = home(client)
    assert (hidden["needs_decision"], hidden["blocked"]) == ([], [])
    assert titles(hidden["recent"]) == ["Code"]
    assert hidden["recent"][0]["ticket_id"] == code["id"]

    work.turn_to("both")
    assert titles(home(client)["needs_decision"]) == ["Paper"]
    assert titles(home(client)["blocked"]) == ["Paper"]


def test_another_organization_sees_nothing(work, stranger):
    ticket = work.add()
    work.move_through(ticket, "in_progress", "review")
    work.block(ticket)
    add_milestone(work, "Today", "2026-12-22")

    assert home(stranger) == {"needs_decision": [], "blocked": [], "due": [], "recent": []}

"""Rules that hold across records: closed projects, links made by fields, and safe removal."""

from datetime import timedelta

import httpx
import pytest
from local_database import run_sql
from sqlalchemy.exc import OperationalError
from test_library import fake_openalex

from research_bridge_server.paper_search.openalex_client import OpenAlex
from research_bridge_server.paper_search.router import get_openalex


def _work(**extra):
    return {"id": "https://openalex.org/W7", "display_name": "A Paper", **extra}


@pytest.fixture
def use_openalex(app):
    def install(handler):
        openalex: OpenAlex = fake_openalex(handler)
        app.dependency_overrides[get_openalex] = lambda: openalex

    return install


@pytest.fixture
def project(client) -> dict:
    body = {"name": "Rules", "short_name": "RUL", "goal": "Hold the rules.", "kind": "both"}
    return client.post("/api/projects", json=body).json()


def _post(client, path, body=None):
    answer = client.post(f"/api{path}", json=body)
    assert answer.status_code < 300, answer.text
    return answer.json()


def _add_paper(client, project, use_openalex, *, question_id=None, **work):
    use_openalex(lambda request: httpx.Response(200, json=_work(**work)))
    body = {"doi": "10.1000/abc", "question_id": question_id}
    return _post(client, f"/projects/{project['id']}/papers", body)


def _linked(client, kind, record_id) -> dict[str, list[str]]:
    groups = client.get(f"/api/{kind}/{record_id}/links").json()["groups"]
    return {group["kind"]: [item["id"] for item in group["items"]] for group in groups}


@pytest.mark.parametrize("closing", ["archive", "delete"])
def test_a_closed_project_refuses_every_change_and_home_still_answers(client, project, closing):
    base = f"/projects/{project['id']}"
    ticket = _post(client, f"{base}/tickets", {"title": "T", "side": "engineering"})
    epic = _post(client, f"{base}/epics", {"title": "E"})
    if closing == "archive":
        _post(client, f"{base}/archive")
    else:
        answer = client.request("DELETE", f"/api{base}", json={"short_name": "RUL"})
        assert answer.status_code == 200

    changes = [
        ("POST", f"{base}/questions", {"text": "Q"}),
        ("POST", f"{base}/tickets", {"title": "U", "side": "engineering"}),
        ("POST", f"{base}/sprints", {"title": "S", "goal": "G"}),
        ("POST", f"{base}/epics", {"title": "F"}),
        ("PATCH", f"/tickets/{ticket['id']}", {"version": ticket["version"], "title": "New"}),
        ("PATCH", f"/epics/{epic['id']}", {"version": epic["version"], "title": "New"}),
    ]
    for method, path, body in changes:
        assert client.request(method, f"/api{path}", json=body).status_code == 409, path

    home = client.get("/api/home")
    assert home.status_code == 200
    assert home.json()["recent"] == []
    assert client.get(f"/api{base}").status_code == 200


def test_fields_that_name_a_record_show_on_both_sides_and_in_the_trace(
    client, project, use_openalex
):
    base = f"/projects/{project['id']}"
    question = _post(client, f"{base}/questions", {"text": "Why?"})
    paper = _add_paper(client, project, use_openalex, question_id=question["id"])
    claim = _post(client, f"{base}/claims", {"text": "Because.", "question_id": question["id"]})
    proof = {"kind": "paper", "target_id": paper["id"], "meaning": "supports"}
    _post(client, f"/claims/{claim['id']}/proofs", proof | {"quote": "so", "page": "2"})

    assert _linked(client, "question", question["id"]) == {
        "paper": [paper["id"]],
        "claim": [claim["id"]],
    }
    assert _linked(client, "paper", paper["id"]) == {
        "question": [question["id"]],
        "claim": [claim["id"]],
    }
    steps = client.get(f"/api/claims/{claim['id']}/trace").json()["steps"]
    recorded = {step["step"] for step in steps if step["status"] == "recorded"}
    assert recorded == {"question", "paper", "claim"}


def test_a_running_experiment_keeps_its_hypothesis_and_a_measure(client, project):
    base = f"/projects/{project['id']}"
    question = _post(client, f"{base}/questions", {"text": "Q"})
    hypothesis = _post(client, f"{base}/hypotheses", {"question_id": question["id"], "text": "H"})
    planned = {"title": "E", "hypothesis_id": hypothesis["id"], "measures": [{"name": "m"}]}
    experiment = _post(client, f"{base}/experiments", planned)
    _post(client, f"/experiments/{experiment['id']}/start", {"version": 1})

    for change in ({"hypothesis_id": None}, {"measures": []}):
        path = f"/api/experiments/{experiment['id']}"
        assert client.patch(path, json=change | {"version": 2}).status_code == 409


def test_a_retracted_paper_flags_the_claim_it_supports(client, project, use_openalex):
    base = f"/projects/{project['id']}"
    paper = _add_paper(client, project, use_openalex, is_retracted=True)
    claim = _post(client, f"{base}/claims", {"text": "C"})
    proof = {"kind": "paper", "target_id": paper["id"], "meaning": "supports"}
    _post(client, f"/claims/{claim['id']}/proofs", proof | {"quote": "q", "page": "1"})

    assert client.get(f"/api/claims/{claim['id']}").json()["flags"] == ["paper_retracted"]


def test_looking_up_a_paper_does_not_hold_the_project(client, project, product_database, app):
    """Holding it while waiting would freeze the server when a second paper is added."""
    address = product_database
    held: list[bool] = []

    def answer(request):
        query = "SELECT 1 FROM projects WHERE id = :id FOR UPDATE NOWAIT"
        try:
            run_sql(address, query, id=project["id"])
            held.append(False)
        except OperationalError:
            held.append(True)
        return httpx.Response(200, json=_work())

    app.dependency_overrides[get_openalex] = lambda: fake_openalex(answer)
    _post(client, f"/projects/{project['id']}/papers", {"doi": "10.1000/abc"})

    assert held == [False]


def test_a_section_takes_only_claims_of_its_project(client, project):
    manuscript = _post(client, f"/projects/{project['id']}/manuscripts", {"title": "M"})
    body = {"name": "Intro", "claims": ["no-such-claim"]}
    answer = client.post(f"/api/manuscripts/{manuscript['id']}/sections", json=body)
    assert answer.status_code == 404
    assert client.get(f"/api/manuscripts/{manuscript['id']}").json()["sections"] == []


def test_a_linked_section_cannot_be_removed_before_its_links(client, project):
    base = f"/projects/{project['id']}"
    manuscript = _post(client, f"{base}/manuscripts", {"title": "M"})
    with_section = _post(client, f"/manuscripts/{manuscript['id']}/sections", {"name": "Intro"})
    section_id = with_section["sections"][0]["id"]
    claim = _post(client, f"{base}/claims", {"text": "C"})
    link = {"from_kind": "claim", "from_id": claim["id"], "to_kind": "section"}
    created = _post(client, f"{base}/links", link | {"to_id": section_id})

    path = f"/api/manuscripts/{manuscript['id']}/sections/{section_id}"
    assert client.delete(path).status_code == 409
    assert client.delete(f"/api/links/{created['id']}").status_code == 204
    assert client.delete(path).status_code == 200


def test_each_paper_plan_has_its_own_deadline(client, project, clock):
    base = f"/projects/{project['id']}"
    due = (clock.now.date() + timedelta(days=5)).isoformat()
    first = _post(client, f"{base}/manuscripts", {"title": "Same", "deadline": due})
    clock.pass_days(1)
    second = _post(client, f"{base}/manuscripts", {"title": "Same", "deadline": due})

    changes = {"version": second["version"], "deadline": None}
    assert client.patch(f"/api/manuscripts/{second['id']}", json=changes).status_code == 200

    assert client.get(f"/api/manuscripts/{first['id']}").json()["deadline"] == due


def test_an_epic_shows_claims_of_its_tickets_and_each_move_is_remembered(client, project):
    base = f"/projects/{project['id']}"
    first = _post(client, f"{base}/epics", {"title": "First"})
    ticket = _post(client, f"{base}/tickets", {"title": "T", "side": "engineering"})
    claim = _post(client, f"{base}/claims", {"text": "It works."})
    link = {"from_kind": "ticket", "from_id": ticket["id"], "to_kind": "claim"}
    _post(client, f"{base}/links", link | {"to_id": claim["id"]})

    path = f"/api/tickets/{ticket['id']}"
    moved = client.patch(path, json={"version": ticket["version"], "epic_id": first["id"]}).json()

    assert moved["epic_id"] == first["id"]
    assert moved["version"] == ticket["version"] + 1
    assert client.get(path).json()["history"][0]["changes"] == [
        {"field": "epic", "before": None, "after": "First"}
    ]
    outcomes = client.get(f"/api/epics/{first['id']}").json()["outcomes"]
    assert [item["id"] for item in outcomes["claim"]] == [claim["id"]]


def test_epics_that_are_off_cannot_be_changed_and_a_stop_keeps_its_reason(client, project):
    base = f"/projects/{project['id']}"
    epic = _post(client, f"{base}/epics", {"title": "E"})
    ticket = _post(client, f"{base}/tickets", {"title": "T", "side": "engineering"})
    stop = {"version": 1, "stopped": True, "stopped_reason": "No time."}
    stopped = client.patch(f"/api/epics/{epic['id']}", json=stop).json()
    assert stopped["stopped_reason"] == "No time."

    client.patch(f"/api{base}", json={"uses_epics": False})

    change = {"version": 2, "title": "New"}
    assert client.patch(f"/api/epics/{epic['id']}", json=change).status_code == 409
    assign = {"version": ticket["version"], "epic_id": epic["id"]}
    assert client.patch(f"/api/tickets/{ticket['id']}", json=assign).status_code == 409


def test_a_paper_plan_counts_only_claims_that_are_in_no_section(client, project):
    base = f"/projects/{project['id']}"
    placed = _post(client, f"{base}/claims", {"text": "Placed."})
    _post(client, f"{base}/claims", {"text": "Loose."})
    _post(client, f"{base}/claims", {"text": "Also loose."})
    manuscript = _post(client, f"{base}/manuscripts", {"title": "M"})
    body = {"name": "Results", "claims": [placed["id"]]}

    plan = _post(client, f"/manuscripts/{manuscript['id']}/sections", body)

    assert [(item["reason"], item["count"]) for item in plan["to_check"]] == [
        ("flagged_claims", 3),
        ("claims_without_proof", 3),
        ("claims_in_no_section", 2),
        ("claims_on_one_run", 0),
    ]


def test_a_trace_marks_what_comes_from_the_extended_chain(client, project):
    base = f"/projects/{project['id']}"
    question = _post(client, f"{base}/questions", {"text": "Why?"})
    claim = _post(client, f"{base}/claims", {"text": "Ours.", "question_id": question["id"]})
    other = _post(client, f"{base}/claims", {"text": "Another.", "question_id": question["id"]})

    steps = client.get(f"/api/claims/{claim['id']}/trace").json()["steps"]

    marked = {item["id"]: item["extended"] for step in steps for item in step["items"]}
    assert marked == {question["id"]: False, claim["id"]: False, other["id"]: True}


@pytest.mark.parametrize("state", ["sent", "accepted", "rejected"])
def test_a_paper_that_left_writing_finishes_its_deadline(client, project, clock, state):
    base = f"/projects/{project['id']}"
    due = (clock.now.date() + timedelta(days=5)).isoformat()
    plan = _post(client, f"{base}/manuscripts", {"title": "M", "deadline": due})
    path = f"/api/manuscripts/{plan['id']}"

    client.patch(path, json={"version": 1, "state": state})
    assert client.get("/api/home").json()["due"] == []
    assert client.get(path).json()["deadline"] == due

    client.patch(path, json={"version": 2, "state": "writing"})
    assert [item["title"] for item in client.get("/api/home").json()["due"]] == ["M deadline"]


def test_an_epic_cannot_be_opened_while_epics_are_off(client, project):
    base = f"/projects/{project['id']}"
    epic = _post(client, f"{base}/epics", {"title": "E"})
    client.patch(f"/api{base}", json={"uses_epics": False})
    assert client.get(f"/api/epics/{epic['id']}").status_code == 409

    client.patch(f"/api{base}", json={"uses_epics": True})
    assert client.get(f"/api/epics/{epic['id']}").status_code == 200

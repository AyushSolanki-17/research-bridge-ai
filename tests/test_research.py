import pytest
from sqlalchemy import text

RESEARCH_PROJECT = {
    "name": "Lab Study",
    "short_name": "LAB",
    "goal": "Record research questions, hypotheses and decisions.",
    "kind": "research",
}

ENGINEERING_PROJECT = {
    "name": "App Build",
    "short_name": "APP",
    "goal": "Engineering only.",
    "kind": "engineering",
}


@pytest.fixture
def project(client) -> dict:
    return client.post("/api/projects", json=RESEARCH_PROJECT).json()


@pytest.fixture
def engineering_project(client) -> dict:
    return client.post("/api/projects", json=ENGINEERING_PROJECT).json()


def create_question(client, project, text_value="Does X improve Y?", **extra) -> dict:
    payload = {"text": text_value, **extra}
    response = client.post(f"/api/projects/{project['id']}/questions", json=payload)
    assert response.status_code == 201
    return response.json()


def create_hypothesis(client, project, question, text_value="X improves Y by 10%") -> dict:
    payload = {"question_id": question["id"], "text": text_value}
    response = client.post(f"/api/projects/{project['id']}/hypotheses", json=payload)
    assert response.status_code == 201
    return response.json()


def create_decision(client, project, **overrides) -> dict:
    payload = {
        "text": "Use method A",
        "reason": "Lower error on the pilot set.",
        "refused": [{"option": "Method B", "why": "Too slow on small runs."}],
        **overrides,
    }
    response = client.post(f"/api/projects/{project['id']}/decisions", json=payload)
    assert response.status_code == 201
    return response.json()


def test_questions_are_created_listed_newest_first_and_shown(client, project, clock):
    first = create_question(
        client,
        project,
        "First question",
        scope="Small benchmark",
        field="NLP",
        expected_output="Table of F1 scores",
        assumptions="Data is clean",
    )
    clock.pass_days(1)
    second = create_question(client, project, "Second question")

    assert first["state"] == "open"
    assert first["answer"] is None
    assert first["dropped_because"] is None
    assert first["version"] == 1
    assert client.get(f"/api/questions/{first['id']}").json() == first
    assert [
        item["id"] for item in client.get(f"/api/projects/{project['id']}/questions").json()
    ] == [
        second["id"],
        first["id"],
    ]


def test_answering_a_research_question_requires_an_answer(client, project):
    question = create_question(client, project)
    path = f"/api/questions/{question['id']}"

    refused = client.patch(path, json={"state": "answered", "version": 1})
    assert refused.status_code == 409
    assert "research question" in refused.json()["detail"].lower()

    answered = client.patch(
        path, json={"state": "answered", "answer": "Yes, on small sets.", "version": 1}
    )
    assert answered.status_code == 200
    assert answered.json()["state"] == "answered"
    assert answered.json()["answer"] == "Yes, on small sets."
    assert answered.json()["version"] == 2


def test_dropping_a_research_question_requires_a_reason(client, project):
    question = create_question(client, project)
    path = f"/api/questions/{question['id']}"

    refused = client.patch(path, json={"state": "dropped", "version": 1})
    assert refused.status_code == 409
    assert "research question" in refused.json()["detail"].lower()

    dropped = client.patch(
        path, json={"state": "dropped", "dropped_because": "Out of scope.", "version": 1}
    )
    assert dropped.status_code == 200
    assert dropped.json()["state"] == "dropped"
    assert dropped.json()["dropped_because"] == "Out of scope."
    assert dropped.json()["version"] == 2


def test_old_question_version_is_refused(client, project):
    question = create_question(client, project)
    path = f"/api/questions/{question['id']}"

    assert client.patch(path, json={"scope": "Updated", "version": 1}).status_code == 200
    stale = client.patch(path, json={"scope": "Old", "version": 1})
    assert stale.status_code == 409
    assert "research question" in stale.json()["detail"].lower()


def test_hypotheses_start_untested_and_are_updated_by_a_person(client, project, clock):
    question = create_question(client, project)
    first = create_hypothesis(client, project, question, "First hypothesis")
    clock.pass_days(1)
    second = create_hypothesis(client, project, question, "Second hypothesis")

    assert first["state"] == "untested"
    assert first["question_id"] == question["id"]
    assert first["version"] == 1

    listed = client.get(f"/api/projects/{project['id']}/hypotheses").json()
    assert [item["id"] for item in listed] == [second["id"], first["id"]]

    updated = client.patch(
        f"/api/hypotheses/{first['id']}",
        json={"state": "supported", "version": 1},
    )
    assert updated.status_code == 200
    assert updated.json()["state"] == "supported"
    assert updated.json()["version"] == 2

    stale = client.patch(
        f"/api/hypotheses/{first['id']}",
        json={"state": "not_supported", "version": 1},
    )
    assert stale.status_code == 409


def test_decision_requires_a_reason_and_keeps_refused_options(client, project):
    question = create_question(client, project)

    missing = client.post(
        f"/api/projects/{project['id']}/decisions",
        json={"text": "Use A", "question_id": question["id"]},
    )
    assert missing.status_code == 422

    blank = client.post(
        f"/api/projects/{project['id']}/decisions",
        json={"text": "Use A", "reason": "   "},
    )
    assert blank.status_code == 422

    decision = create_decision(client, project, question_id=question["id"])
    assert decision["question_id"] == question["id"]
    assert decision["reason"] == "Lower error on the pilot set."
    assert decision["refused"] == [{"option": "Method B", "why": "Too slow on small runs."}]
    assert decision["decided_by"] == "person"
    assert decision["replaces"] is None
    assert decision["replaced_by"] is None
    assert client.get(f"/api/decisions/{decision['id']}").json() == decision


def test_decision_can_be_replaced_once_and_both_stay_visible(client, project, clock):
    question = create_question(client, project)
    original = create_decision(client, project, question_id=question["id"])
    clock.pass_days(2)

    replacement_response = client.post(
        f"/api/decisions/{original['id']}/replace",
        json={
            "text": "Use method C",
            "reason": "Method A failed on the larger set.",
            "refused": [{"option": "Method A", "why": "Unstable variance."}],
        },
    )
    assert replacement_response.status_code == 201
    replacement = replacement_response.json()

    assert replacement["replaces"] == original["id"]
    assert replacement["replaced_by"] is None
    assert replacement["question_id"] == question["id"]

    old_after = client.get(f"/api/decisions/{original['id']}").json()
    assert old_after["replaced_by"] == replacement["id"]

    listed = client.get(f"/api/projects/{project['id']}/decisions").json()
    assert [item["id"] for item in listed] == [replacement["id"], original["id"]]

    twice = client.post(
        f"/api/decisions/{original['id']}/replace",
        json={"text": "Use method D", "reason": "Trying to replace twice."},
    )
    assert twice.status_code == 409


def test_decision_cannot_be_updated_or_deleted_in_the_database(app, client, project):
    decision = create_decision(client, project)

    with (
        app.state.engine.connect() as connection,
        pytest.raises(Exception, match="never changed or deleted"),
    ):
        connection.execute(
            text("UPDATE decisions SET text = 'Changed' WHERE id = :id"),
            {"id": decision["id"]},
        )

    with (
        app.state.engine.connect() as connection,
        pytest.raises(Exception, match="never changed or deleted"),
    ):
        connection.execute(
            text("DELETE FROM decisions WHERE id = :id"),
            {"id": decision["id"]},
        )


def test_engineering_project_refuses_new_research_records(client, engineering_project):
    project_id = engineering_project["id"]

    q = client.post(f"/api/projects/{project_id}/questions", json={"text": "Why?"})
    assert q.status_code == 409

    d = client.post(
        f"/api/projects/{project_id}/decisions",
        json={"text": "Use A", "reason": "Because."},
    )
    assert d.status_code == 409

    h = client.post(
        f"/api/projects/{project_id}/hypotheses",
        json={"question_id": "missing", "text": "H1"},
    )
    assert h.status_code == 409


def test_another_organization_sees_and_changes_nothing(client, stranger, project):
    question = create_question(client, project)
    hypothesis = create_hypothesis(client, project, question)
    decision = create_decision(client, project, question_id=question["id"])
    project_id = project["id"]

    assert stranger.get(f"/api/projects/{project_id}/questions").status_code == 404
    assert (
        stranger.post(f"/api/projects/{project_id}/questions", json={"text": "X"}).status_code
        == 404
    )
    assert stranger.get(f"/api/questions/{question['id']}").status_code == 404
    assert (
        stranger.patch(
            f"/api/questions/{question['id']}", json={"scope": "No", "version": 1}
        ).status_code
        == 404
    )

    assert stranger.get(f"/api/projects/{project_id}/hypotheses").status_code == 404
    assert (
        stranger.post(
            f"/api/projects/{project_id}/hypotheses",
            json={"question_id": question["id"], "text": "X"},
        ).status_code
        == 404
    )
    assert (
        stranger.patch(
            f"/api/hypotheses/{hypothesis['id']}",
            json={"state": "supported", "version": 1},
        ).status_code
        == 404
    )

    assert stranger.get(f"/api/projects/{project_id}/decisions").status_code == 404
    assert (
        stranger.post(
            f"/api/projects/{project_id}/decisions",
            json={"text": "X", "reason": "Y"},
        ).status_code
        == 404
    )
    assert stranger.get(f"/api/decisions/{decision['id']}").status_code == 404
    assert (
        stranger.post(
            f"/api/decisions/{decision['id']}/replace",
            json={"text": "X", "reason": "Y"},
        ).status_code
        == 404
    )


def answer_with(client, question, behind):
    return client.patch(
        f"/api/questions/{question['id']}",
        json={"state": "answered", "answer": "Yes.", "answer_behind": behind, "version": 1},
    )


def test_an_answer_keeps_the_experiments_behind_it(client, project):
    question = create_question(client, project)
    experiment = client.post(
        f"/api/projects/{project['id']}/experiments", json={"title": "Bench"}
    ).json()

    answered = answer_with(client, question, [experiment["id"]])

    assert answered.status_code == 200
    shown = client.get(f"/api/questions/{question['id']}").json()
    assert shown["answer_behind"] == [experiment["id"]]


def test_an_answer_refuses_records_that_are_not_in_the_project(client, project):
    question = create_question(client, project)
    other = client.post(
        "/api/projects",
        json={"name": "Other", "short_name": "OTH", "goal": "g", "kind": "research"},
    ).json()
    elsewhere = client.post(
        f"/api/projects/{other['id']}/experiments", json={"title": "Elsewhere"}
    ).json()

    for behind in (["nope"], [elsewhere["id"]]):
        assert answer_with(client, question, behind).status_code == 404
    for behind in ([""], ["x" * 10_000], ["nope"] * 101):
        assert answer_with(client, question, behind).status_code == 422
    assert client.get(f"/api/questions/{question['id']}").json()["state"] == "open"

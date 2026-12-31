import sys
from pathlib import Path
from uuid import uuid4

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "library" / "src"))

from research_bridge._otlp import encode_otlp_logs

RESEARCH_PROJECT = {
    "name": "Scoring Project",
    "short_name": "SCR",
    "goal": "Recount scores from predictions.",
    "kind": "both",
}


@pytest.fixture
def project(client) -> dict:
    return client.post("/api/projects", json=RESEARCH_PROJECT).json()


@pytest.fixture
def ticket(client, project) -> dict:
    return client.post(
        f"/api/projects/{project['id']}/tickets",
        json={"title": "Eval run", "side": "engineering"},
    ).json()


def _send(client, events: list[dict]):
    response = client.post("/api/otlp/v1/logs", json=encode_otlp_logs(events))
    assert response.status_code == 200, response.text
    return response.json()


def test_582_answers_for_544_documents_recounts_81_4_to_80_1(client, ticket):
    # 544 unique documents: 436 right (80.1%), 108 wrong -> 436 / 544 = 80.147% (rounds to 80.1).
    # Add 38 repeated right answers for documents whose final answer is also right ->
    # 474 / 582 = 81.443% (rounds to 81.4) when repeats are not removed!
    rows = []
    for i in range(436):
        rows.append({"document_id": f"doc-{i}", "predicted": "yes", "expected": "yes"})
    for i in range(436, 544):
        rows.append({"document_id": f"doc-{i}", "predicted": "no", "expected": "yes"})
    # Repeated earlier entries that are right (38 extra answers).
    for i in range(38):
        rows.insert(0, {"document_id": f"doc-{i}", "predicted": "yes", "expected": "yes"})
    assert len(rows) == 582

    run_id = str(uuid4())
    _send(
        client,
        [
            {"run_id": run_id, "number": 1, "kind": "start", "target": ticket["key"]},
            {"run_id": run_id, "number": 2, "kind": "result", "name": "accuracy", "value": 81.4},
            {
                "run_id": run_id,
                "number": 3,
                "kind": "predictions",
                "metric": "accuracy",
                "sent_score": 81.4,
                "rows": rows,
            },
            {"run_id": run_id, "number": 4, "kind": "finish"},
        ],
    )

    run = client.get(f"/api/runs/{run_id}").json()
    recount = run["recount"]
    assert recount["name"] == "accuracy"
    assert recount["sent"] == 81.4
    assert round(recount["counted"], 1) == 80.1
    assert recount["answers"] == 582
    assert recount["documents"] == 544
    assert recount["repeated"] == 38
    assert recount["missing"] == 0

    versions = run["results"][0]["versions"]
    assert [v["value"] for v in versions] == ["81.4", "80.1"]
    assert versions[1]["source"] == "counted_again"
    assert "counted again" in versions[1]["reason"].lower()
    assert "proved" not in versions[1]["reason"].lower()

    repeated = client.get(f"/api/runs/{run_id}/answers?only=repeated").json()
    assert len(repeated) == 38
    wrong = client.get(f"/api/runs/{run_id}/answers?only=wrong").json()
    assert len(wrong) == 108


def test_missing_documents_only_right_or_wrong_and_delete_answers(client, ticket):
    run_id = str(uuid4())
    _send(
        client,
        [
            {"run_id": run_id, "number": 1, "kind": "start", "target": ticket["key"]},
            {"run_id": run_id, "number": 2, "kind": "result", "name": "accuracy", "value": 0.5},
            {
                "run_id": run_id,
                "number": 3,
                "kind": "predictions",
                "metric": "accuracy",
                "sent_score": 0.5,
                "only_right_or_wrong": True,
                "rows": [
                    {"document_id": "d1", "right": True},
                    {"document_id": "d2", "right": False},
                    {"document_id": "d3", "missing": True},
                ],
            },
        ],
    )

    answers = client.get(f"/api/runs/{run_id}/answers").json()
    assert all(a["predicted"] is None and a["expected"] is None for a in answers)
    missing = client.get(f"/api/runs/{run_id}/answers?only=missing").json()
    assert [m["document_id"] for m in missing] == ["d3"]

    # Deleting answers keeps the score and recount summary intact.
    deleted = client.delete(f"/api/runs/{run_id}/answers")
    assert deleted.status_code == 204
    assert client.get(f"/api/runs/{run_id}/answers").json() == []
    run = client.get(f"/api/runs/{run_id}").json()
    assert run["results"][0]["value"] == "0.5"
    assert run["recount"]["missing"] == 1


def test_unknown_score_says_cannot_be_counted_here(client, ticket):
    run_id = str(uuid4())
    _send(
        client,
        [
            {"run_id": run_id, "number": 1, "kind": "start", "target": ticket["key"]},
            {
                "run_id": run_id,
                "number": 2,
                "kind": "predictions",
                "metric": "bleu_custom",
                "sent_score": 42.0,
                "rows": [{"document_id": "d1", "predicted": "a", "expected": "b"}],
            },
        ],
    )
    run = client.get(f"/api/runs/{run_id}").json()
    assert run["recount"]["counted"] is None
    assert run["recount"]["message"] == "Cannot be counted here."


def test_another_organization_cannot_read_or_delete_answers(client, stranger, ticket):
    run_id = str(uuid4())
    _send(client, [{"run_id": run_id, "number": 1, "kind": "start", "target": ticket["key"]}])
    assert stranger.get(f"/api/runs/{run_id}/answers").status_code == 404
    assert stranger.delete(f"/api/runs/{run_id}/answers").status_code == 404


def test_qa_delete_answers_redacts_prediction_events_and_validates_only_param(client, ticket):
    run_id = str(uuid4())
    _send(
        client,
        [
            {"run_id": run_id, "number": 1, "kind": "start", "target": ticket["key"]},
            {
                "run_id": run_id,
                "number": 2,
                "kind": "predictions",
                "metric": "mae",
                "sent_score": 2.5,
                "rows": [{"document_id": "d1", "predicted": 3, "expected": 1}],
            },
            {"run_id": run_id, "number": 3, "kind": "result", "name": "mae", "value": 2.5},
        ],
    )
    assert client.get(f"/api/runs/{run_id}/answers?only=zzz").status_code == 422
    run = client.get(f"/api/runs/{run_id}").json()
    assert run["recount"]["sent"] == 2.5
    assert run["recount"]["counted"] == 2.0
    assert run["results"][0]["unit"] != "%"

    assert client.delete(f"/api/runs/{run_id}/answers").status_code == 204
    events = client.get(f"/api/runs/{run_id}/events?kind=predictions").json()
    assert events[0]["payload"]["rows"] == []
    assert events[0]["payload"]["answers_deleted"] is True


def test_answers_sent_in_parts_are_counted_once_all_have_arrived(client, ticket):
    run_id = str(uuid4())
    right = [{"document_id": "1", "right": True}]
    wrong = [{"document_id": "2", "right": False}]
    _send(
        client,
        [
            {"run_id": run_id, "number": 1, "kind": "start", "target": ticket["key"]},
            {"run_id": run_id, "number": 2, "kind": "result", "name": "accuracy", "value": 50.0},
            {"run_id": run_id, "number": 3, "kind": "predictions", "rows": right, "more": True},
            {"run_id": run_id, "number": 4, "kind": "predictions", "rows": wrong},
        ],
    )

    result = client.get(f"/api/runs/{run_id}").json()["results"][0]
    assert [version["value"] for version in result["versions"]] == ["50.0"]


def test_a_later_answer_that_restores_the_sent_score_also_restores_the_value(client, ticket):
    run_id = str(uuid4())
    right = [{"document_id": "1", "right": True}]
    wrong = [{"document_id": "2", "right": False}]
    _send(
        client,
        [
            {"run_id": run_id, "number": 1, "kind": "start", "target": ticket["key"]},
            {"run_id": run_id, "number": 2, "kind": "result", "name": "accuracy", "value": 50.0},
            {"run_id": run_id, "number": 3, "kind": "predictions", "rows": right},
            {"run_id": run_id, "number": 4, "kind": "predictions", "rows": wrong},
        ],
    )

    result = client.get(f"/api/runs/{run_id}").json()["results"][0]
    assert result["value"] == "50.0"


def test_another_result_does_not_replace_the_recount_of_a_score(client, ticket):
    run_id = str(uuid4())
    rows = [{"document_id": "1", "right": True}, {"document_id": "2", "right": False}]
    _send(
        client,
        [
            {"run_id": run_id, "number": 1, "kind": "start", "target": ticket["key"]},
            {"run_id": run_id, "number": 2, "kind": "result", "name": "accuracy", "value": 81.4},
            {"run_id": run_id, "number": 3, "kind": "predictions", "rows": rows},
            {"run_id": run_id, "number": 4, "kind": "result", "name": "loss", "value": 0.3},
        ],
    )

    recount = client.get(f"/api/runs/{run_id}").json()["recount"]
    assert (recount["name"], recount["counted"]) == ("accuracy", 50.0)

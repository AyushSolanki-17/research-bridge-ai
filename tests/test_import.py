import io
import json
import sys
import zipfile
from pathlib import Path
from uuid import uuid4

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "library" / "src"))

from research_bridge._otlp import encode_otlp_logs

RESEARCH_PROJECT = {
    "name": "Import Project",
    "short_name": "IMP",
    "goal": "Import offline runs.",
    "kind": "both",
}


@pytest.fixture
def project(client) -> dict:
    return client.post("/api/projects", json=RESEARCH_PROJECT).json()


@pytest.fixture
def ticket(client, project) -> dict:
    return client.post(
        f"/api/projects/{project['id']}/tickets",
        json={"title": "Offline run", "side": "engineering"},
    ).json()


def _make_rbrun(entries: dict[str, bytes]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for name, content in entries.items():
            zf.writestr(name, content)
    return buf.getvalue()


def test_import_rbrun_twice_and_half_live_half_file(client, project, ticket):
    run_id = str(uuid4())
    event1 = {"run_id": run_id, "number": 1, "kind": "start", "target": ticket["key"]}
    event2 = {
        "run_id": run_id,
        "number": 2,
        "kind": "metric",
        "name": "loss",
        "step": 1,
        "value": 0.9,
    }
    event3 = {
        "run_id": run_id,
        "number": 3,
        "kind": "metric",
        "name": "loss",
        "step": 2,
        "value": 0.5,
    }
    event4 = {"run_id": run_id, "number": 4, "kind": "finish"}

    # Send first half live.
    live = client.post("/api/otlp/v1/logs", json=encode_otlp_logs([event1, event2]))
    assert live.status_code == 200

    # Pack full run (plus one broken line) into .rbrun and import.
    lines = [
        json.dumps(event1),
        json.dumps(event2),
        "{broken-json",
        json.dumps(event3),
        json.dumps(event4),
    ]
    archive = _make_rbrun({"events.jsonl": "\n".join(lines).encode("utf-8")})

    preview = client.post(
        f"/api/projects/{project['id']}/runs/import?preview=true",
        files={"file": ("run.rbrun", archive, "application/zip")},
    )
    assert preview.status_code == 200, preview.text
    assert preview.json()["new"] == 2
    assert preview.json()["already_there"] == 2
    assert preview.json()["errors"] == [{"line": 3, "message": "Line is not valid JSON."}]

    first = client.post(
        f"/api/projects/{project['id']}/runs/import",
        files={"file": ("run.rbrun", archive, "application/zip")},
    )
    assert first.status_code == 200, first.text
    assert first.json()["new"] == 2
    assert first.json()["already_there"] == 2
    assert len(first.json()["errors"]) == 1

    # Sending the same archive twice reports all 4 valid events as already_there.
    second = client.post(
        f"/api/projects/{project['id']}/runs/import",
        files={"file": ("run.rbrun", archive, "application/zip")},
    )
    assert second.status_code == 200
    assert second.json()["new"] == 0
    assert second.json()["already_there"] == 4

    run = client.get(f"/api/runs/{run_id}").json()
    assert run["state"] == "finished"


def test_import_refuses_harmful_archives(client, project):
    traversal = _make_rbrun({"../evil.txt": b"nope"})
    r1 = client.post(
        f"/api/projects/{project['id']}/runs/import",
        files={"file": ("bad.rbrun", traversal, "application/zip")},
    )
    assert r1.status_code == 422

    unknown = _make_rbrun({"events.jsonl": b"", "script.py": b"print(1)"})
    r2 = client.post(
        f"/api/projects/{project['id']}/runs/import",
        files={"file": ("bad.rbrun", unknown, "application/zip")},
    )
    assert r2.status_code == 422


def test_import_csv_preview_and_typed_by_person(client, project, ticket):
    csv_data = b"lr,accuracy\n0.001,0.82\n0.01,0.79\n"
    preview = client.post(
        f"/api/projects/{project['id']}/runs/import?preview=true",
        files={"file": ("results.csv", csv_data, "text/csv")},
    )
    assert preview.status_code == 200
    assert preview.json()["columns"] == ["lr", "accuracy"]
    assert preview.json()["preview"] is True

    imported = client.post(
        f"/api/projects/{project['id']}/runs/import"
        f"?ticket={ticket['id']}&settings=lr&results=accuracy",
        files={"file": ("results.csv", csv_data, "text/csv")},
    )
    assert imported.status_code == 200, imported.text
    assert imported.json()["new"] == 2
    runs = client.get(f"/api/projects/{project['id']}/runs").json()
    assert len(runs) == 2
    assert all(r["sent_by"] == "typed_by_person" for r in runs)
    assert all(r["results"][0]["source"] == "typed_by_person" for r in runs)


def test_another_organization_cannot_import(client, stranger, project):
    archive = _make_rbrun({"events.jsonl": b""})
    response = stranger.post(
        f"/api/projects/{project['id']}/runs/import",
        files={"file": ("run.rbrun", archive, "application/zip")},
    )
    assert response.status_code == 404


def test_qa_import_validates_columns_dedupes_csv_and_refuses_utf16(client, project, ticket):
    csv_data = b"lr,accuracy\n0.001,0.82\n"
    bad_col = client.post(
        f"/api/projects/{project['id']}/runs/import?ticket={ticket['id']}&results=zzz",
        files={"file": ("results.csv", csv_data, "text/csv")},
    )
    assert bad_col.status_code == 422

    first = client.post(
        f"/api/projects/{project['id']}/runs/import"
        f"?ticket={ticket['id']}&settings=lr&results=accuracy",
        files={"file": ("results.csv", csv_data, "text/csv")},
    )
    assert first.status_code == 200
    assert first.json()["new"] == 1
    assert first.json()["already_there"] == 0

    second = client.post(
        f"/api/projects/{project['id']}/runs/import"
        f"?ticket={ticket['id']}&settings=lr&results=accuracy",
        files={"file": ("results.csv", csv_data, "text/csv")},
    )
    assert second.status_code == 200
    assert second.json()["new"] == 0
    assert second.json()["already_there"] == 1

    utf16 = "lr,accuracy\n0.1,0.9\n".encode("utf-16")
    assert (
        client.post(
            f"/api/projects/{project['id']}/runs/import?preview=true",
            files={"file": ("utf16.csv", utf16, "text/csv")},
        ).status_code
        == 422
    )

    damaged_zip = b"PK\x03\x04corrupted"
    assert (
        client.post(
            f"/api/projects/{project['id']}/runs/import",
            files={"file": ("bad.rbrun", damaged_zip, "application/zip")},
        ).status_code
        == 422
    )


def test_equal_rows_of_one_file_are_separate_runs(client, project, ticket):
    address = (
        f"/api/projects/{project['id']}/runs/import?ticket={ticket['id']}&settings=lr&results=acc"
    )
    files = {"file": ("results.csv", b"lr,acc\n7,0.9\n7,0.9\n", "text/csv")}

    first = client.post(address, files=files).json()
    preview = client.post(f"{address}&preview=true", files=files).json()
    second = client.post(address, files=files).json()

    assert (first["new"], first["already_there"]) == (2, 0)
    assert (preview["new"], preview["already_there"]) == (0, 2)
    assert (second["new"], second["already_there"]) == (0, 2)


def test_a_csv_with_a_nul_byte_names_the_line(client, project, ticket):
    address = f"/api/projects/{project['id']}/runs/import?ticket={ticket['id']}&results=acc"
    files = {"file": ("results.csv", b"acc\n\x00\n", "text/csv")}

    answer = client.post(address, files=files).json()

    assert answer["new"] == 0
    assert answer["errors"][0]["line"] == 2

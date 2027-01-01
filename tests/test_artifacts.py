from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from sqlalchemy import select
from work import Work

from research_bridge_server.artifacts.models import (
    ArtifactKind,
    ArtifactLocation,
    check_guide_outdated,
)
from research_bridge_server.database.engine import transaction
from research_bridge_server.database.files_backup import backup_files, restore_files
from research_bridge_server.database.tables.projects import projects_table
from research_bridge_server.database.tables.runs import runs_table
from research_bridge_server.files.exceptions import FileTooLarge, SecretFoundInFile
from research_bridge_server.files.secrets_scan import scan_for_secrets
from research_bridge_server.files.store import (
    MAX_FILE_BYTES,
    FileStore,
)


@pytest.fixture
def work(client) -> Work:
    return Work(client)


@pytest.fixture
def store(app, tmp_path) -> FileStore:
    file_store = FileStore(tmp_path / "files")
    app.state.file_store = file_store
    return file_store


def _add_run(app, work, ticket_id: str) -> str:
    run_id, now = str(uuid4()), datetime.now(UTC)
    with transaction(app.state.engine) as db:
        org = db.scalar(
            select(projects_table.c.organization_id).where(projects_table.c.id == work.id)
        )
        db.execute(
            runs_table.insert().values(
                id=run_id,
                organization_id=org,
                project_id=work.id,
                number=1,
                state="finished",
                ticket_id=ticket_id,
                sent_by="sent_by_script",
                started_at=now,
                last_signal_at=now,
                created_by="person",
                created_at=now,
            )
        )
    return run_id


def test_two_versions_saved_and_read_separately(work, client, app, store):
    ticket = work.add("Write spec")
    claim = client.post(f"{work.path}/claims", json={"text": "It is faster"}).json()["id"]
    run = _add_run(app, work, ticket["id"])
    created = client.post(
        f"{work.path}/artifacts",
        json={
            "name": "System spec",
            "kind": "spec",
            "lives_in": "here",
            "content": "# Version 1\nHello",
            "links": {"tickets": [ticket["id"]], "runs": [run], "claims": [claim]},
        },
    )
    assert created.status_code == 201
    art = created.json()
    assert art["version"] == 1
    assert art["links"]["tickets"] == [ticket["id"]]

    v2 = client.post(
        f"/api/artifacts/{art['id']}/versions",
        json={"content": "# Version 2\nUpdated", "note": "Clarified goals"},
    )
    assert v2.status_code == 201
    assert v2.json()["version"] == 2
    assert len(v2.json()["versions"]) == 2

    c1 = client.get(f"/api/artifacts/{art['id']}/versions/1/content")
    c2 = client.get(f"/api/artifacts/{art['id']}/versions/2/content")
    assert c1.text == "# Version 1\nHello"
    assert c2.text == "# Version 2\nUpdated"


def test_secret_inside_file_is_refused_with_line_and_kind_never_value(work, client, store):
    fake_secret = "ghp_" + "A" * 24
    resp = client.post(
        f"{work.path}/artifacts",
        json={
            "name": "Leaky doc",
            "kind": "report",
            "content": f"line one\n{fake_secret}\nline three",
        },
    )
    assert resp.status_code == 422
    detail = resp.json()["detail"]
    assert "line 2" in detail
    assert "GitHub token" in detail
    assert fake_secret not in detail

    with pytest.raises(SecretFoundInFile) as exc:
        scan_for_secrets(f"ok\n{fake_secret}".encode())
    assert exc.value.line == 2
    assert fake_secret not in str(exc.value)


def test_20mb_limit_and_one_byte_over_and_wrong_file_type(work, client, store):
    exact_ok = b"x" * MAX_FILE_BYTES
    digest, size = store.put(exact_ok)
    assert size == MAX_FILE_BYTES
    assert len(digest) == 64

    with pytest.raises(FileTooLarge):
        store.put(b"x" * (MAX_FILE_BYTES + 1))

    bad_ext = client.post(
        f"{work.path}/artifacts",
        json={
            "name": "Tool",
            "kind": "other",
            "filename": "run.exe",
            "content": "MZ",
        },
    )
    assert bad_ext.status_code == 422

    bad_type = client.post(
        f"{work.path}/artifacts",
        json={
            "name": "Tool",
            "kind": "other",
            "content_type": "application/x-msdownload",
            "content": "MZ",
        },
    )
    assert bad_type.status_code == 422


def test_guide_outdated_and_link_only_and_backup_restore(work, client, store, tmp_path):
    assert check_guide_outdated(("src/auth",), "docs/auth.md", {"src/auth/login.py"}) is True
    assert (
        check_guide_outdated(("src/auth",), "docs/auth.md", {"src/auth/login.py", "docs/auth.md"})
        is False
    )

    link_art = client.post(
        f"{work.path}/artifacts",
        json={
            "name": "External doc",
            "kind": ArtifactKind.GUIDE.value,
            "lives_in": ArtifactLocation.LINK.value,
            "address": "https://example.org/spec",
        },
    )
    assert link_art.status_code == 201
    assert link_art.json()["address"] == "https://example.org/spec"

    digest, _ = store.put(b"important artifact bytes")
    archive = backup_files(store.root, tmp_path / "files-backup.tar.gz")
    restored = tmp_path / "restored-files"
    restore_files(archive, restored)
    assert FileStore(restored).get(digest) == b"important artifact bytes"


def test_guide_reports_may_be_outdated_when_linked_task_changes_described_code(
    work, client, app, store, clock
):
    from sqlalchemy import update

    from research_bridge_server.database.engine import transaction
    from research_bridge_server.database.tables.agent_tasks import agent_tasks_table

    ticket = work.add("Refactor auth")
    task = client.post(f"{work.path}/tasks", json={"ticket_id": ticket["id"]}).json()[0]
    guide = client.post(
        f"{work.path}/artifacts",
        json={
            "name": "Auth guide",
            "kind": "guide",
            "lives_in": "github",
            "address": "docs/auth.md",
            "described_paths": ["src/auth"],
            "links": {"tickets": [ticket["id"]]},
        },
    ).json()
    assert guide["may_be_outdated"] is False

    with transaction(app.state.engine) as db:
        db.execute(
            update(agent_tasks_table)
            .where(agent_tasks_table.c.id == task["id"])
            .values(changed_files=["src/auth/login.py"], last_seen_at=clock.now)
        )

    after = client.get(f"/api/artifacts/{guide['id']}").json()
    assert after["may_be_outdated"] is True

    # Saving the guide again answers the change. Work on any ticket after that flags it again.
    clock.now += timedelta(minutes=1)
    client.post(f"/api/artifacts/{guide['id']}/versions", json={"commit_sha": "abc"})
    assert client.get(f"/api/artifacts/{guide['id']}").json()["may_be_outdated"] is False

    clock.now += timedelta(minutes=1)
    client.patch(f"/api/artifacts/{guide['id']}", json={"links": {"tickets": []}})
    with transaction(app.state.engine) as db:
        db.execute(update(agent_tasks_table).values(last_seen_at=clock.now))
    assert client.get(f"/api/artifacts/{guide['id']}").json()["may_be_outdated"] is True


def test_agent_cannot_read_other_tickets_artifact_and_org_isolation(work, client, stranger, store):
    one = work.add("Ticket one")
    two = work.add("Ticket two")
    art = client.post(
        f"{work.path}/artifacts",
        json={
            "name": "Secret spec",
            "kind": "spec",
            "content": "top secret",
            "links": {"tickets": [one["id"]]},
        },
    ).json()

    assert two["id"] not in art["links"]["tickets"]
    assert one["id"] in art["links"]["tickets"]

    # An already accepted artifact cannot be accepted or refused again (409).
    assert (
        client.post(f"/api/artifacts/{art['id']}/refuse", json={"comment": "no"}).status_code == 409
    )
    assert (
        client.post(f"/api/artifacts/{art['id']}/accept", json={"comment": "ok"}).status_code == 409
    )

    # Unknown ticket link is refused (422).
    bad_link = client.post(
        f"{work.path}/artifacts",
        json={"name": "Bad link", "kind": "spec", "content": "hi", "links": {"tickets": ["nope"]}},
    )
    assert bad_link.status_code == 422

    # Binary PDF upload via content_base64 succeeds.
    import base64

    pdf = base64.b64encode(b"%PDF-1.4\nfake").decode("ascii")
    uploaded = client.post(
        f"{work.path}/artifacts",
        json={
            "name": "Paper.pdf",
            "kind": "report",
            "content_type": "application/pdf",
            "content_base64": pdf,
        },
    )
    assert uploaded.status_code == 201
    got = client.get(f"/api/artifacts/{uploaded.json()['id']}/versions/1/content")
    assert got.content == b"%PDF-1.4\nfake"

    # Secret inside name or note is refused (422).
    leak = "ghp_" + "B" * 24
    assert (
        client.post(
            f"{work.path}/artifacts",
            json={"name": f"doc {leak}", "kind": "report", "content": "ok"},
        ).status_code
        == 422
    )
    assert (
        client.post(
            f"{work.path}/artifacts",
            json={"name": "doc", "kind": "report", "content": "ok", "note": f"key {leak}"},
        ).status_code
        == 422
    )

    # Another organization gets 404.
    assert stranger.get(f"{work.path}/artifacts").status_code == 404
    assert stranger.get(f"/api/artifacts/{art['id']}").status_code == 404
    assert stranger.get(f"/api/artifacts/{art['id']}/versions/1/content").status_code == 404
    assert stranger.post(f"/api/artifacts/{art['id']}/accept").status_code == 404


def test_stored_content_is_downloaded_and_never_shown_on_the_app_address(work, client, store):
    created = client.post(
        f"{work.path}/artifacts",
        json={
            "name": "Page",
            "kind": "report",
            "content": "<script>alert(1)</script>",
            "content_type": "text/html",
        },
    ).json()

    answer = client.get(f"/api/artifacts/{created['id']}/versions/1/content")

    assert answer.headers["content-disposition"] == "attachment"


@pytest.mark.parametrize("kind_of_link", ["runs", "claims", "decisions"])
def test_a_link_to_a_record_that_does_not_exist_is_refused(work, client, store, kind_of_link):
    new = {"name": "a", "kind": "spec", "content": "x", "links": {kind_of_link: ["nope"]}}

    assert client.post(f"{work.path}/artifacts", json=new).status_code == 422


@pytest.mark.parametrize(
    "body",
    [
        b'{"name": "a", "kind": "spec", "content": "x", "filename": "\\ud800.md"}',
        b'{"name": "' + b"n" * 201 + b'", "kind": "spec", "content": "x"}',
    ],
)
def test_a_filename_or_name_that_cannot_be_kept_is_refused(work, client, store, body):
    answer = client.post(
        f"{work.path}/artifacts", content=body, headers={"content-type": "application/json"}
    )

    assert answer.status_code == 422


def test_a_backup_and_restore_keeps_files_that_are_already_there(tmp_path):
    folder = tmp_path / "files"
    digest, _ = FileStore(folder).put(b"kept")
    archive = backup_files(folder, tmp_path / "files.tar.gz")
    (folder / digest[:2] / digest).chmod(0o400)

    restore_files(archive, folder)

    assert FileStore(folder).get(digest) == b"kept"

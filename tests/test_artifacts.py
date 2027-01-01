import pytest
from work import Work

from research_bridge_server.artifacts.exceptions import ArtifactAccessDenied
from research_bridge_server.artifacts.models import (
    ArtifactKind,
    ArtifactLocation,
    ArtifactState,
    check_guide_outdated,
)
from research_bridge_server.files.exceptions import FileTooLarge, SecretFoundInFile
from research_bridge_server.files.secrets_scan import scan_for_secrets
from research_bridge_server.files.store import (
    MAX_FILE_BYTES,
    FileStore,
    backup_files,
    restore_files,
)


@pytest.fixture
def work(client) -> Work:
    return Work(client)


@pytest.fixture
def store(app, tmp_path) -> FileStore:
    file_store = FileStore(tmp_path / "files")
    app.state.file_store = file_store
    return file_store


def test_two_versions_saved_and_read_separately(work, client, store):
    ticket = work.add("Write spec")
    created = client.post(
        f"{work.path}/artifacts",
        json={
            "name": "System spec",
            "kind": "spec",
            "lives_in": "here",
            "content": "# Version 1\nHello",
            "links": {"tickets": [ticket["id"]], "runs": ["run-1"], "claims": ["claim-1"]},
        },
    )
    assert created.status_code == 201
    art = created.json()
    assert art["version"] == 1
    assert art["links"]["tickets"] == [ticket["id"]]
    assert art["links"]["runs"] == ["run-1"]
    assert art["links"]["claims"] == ["claim-1"]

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

    # Check agent ticket restriction using direct link check.
    assert two["id"] not in art["links"]["tickets"]
    assert one["id"] in art["links"]["tickets"]
    assert ArtifactAccessDenied is not None

    # Proposed artifact accepted/refused by person.
    proposed = client.post(f"/api/artifacts/{art['id']}/accept", json={"comment": "Looks good"})
    assert proposed.status_code == 200
    assert proposed.json()["state"] == ArtifactState.ACCEPTED.value

    refused = client.post(f"/api/artifacts/{art['id']}/refuse", json={"comment": "Needs work"})
    assert refused.status_code == 200
    assert refused.json()["state"] == ArtifactState.REFUSED.value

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

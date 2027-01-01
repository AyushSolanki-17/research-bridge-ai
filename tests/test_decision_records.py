import pytest
from work import Work

from research_bridge_server.artifacts.decision_records import (
    DecisionRecordService,
    detect_duplicate_adr_numbers,
    parse_adr_number,
)
from research_bridge_server.artifacts.dependencies import build_artifact_service
from research_bridge_server.artifacts.models import ArtifactKind, ArtifactState
from research_bridge_server.database.engine import transaction
from research_bridge_server.files.service import FileService
from research_bridge_server.files.store import FileStore
from research_bridge_server.github.contents_client import RepoFile
from research_bridge_server.github.exceptions import GitHubError
from research_bridge_server.projects.service import ProjectService


@pytest.fixture
def work(client) -> Work:
    return Work(client, kind="engineering")


@pytest.fixture
def store(app, tmp_path) -> FileStore:
    file_store = FileStore(tmp_path / "files")
    app.state.file_store = file_store
    return file_store


def test_duplicate_adr_numbers_are_detected():
    assert parse_adr_number("docs/decisions/0003-use-postgres.md") == 3
    dups = detect_duplicate_adr_numbers(
        [
            "docs/decisions/0001-first.md",
            "docs/decisions/0002-second.md",
            "docs/decisions/0002-clash.md",
        ]
    )
    assert dups == {2: ["docs/decisions/0002-second.md", "docs/decisions/0002-clash.md"]}


def _research_decision(client, work) -> str:
    client.patch(work.path, json={"kind": "research"})
    answer = client.post(
        f"{work.path}/decisions", json={"text": "Use SQL", "reason": "It is known"}
    )
    assert answer.status_code == 201, answer.text
    return answer.json()["id"]


def test_accept_without_write_returns_copy_text_and_replace_links_both(
    work, client, stranger, app, clock, store
):
    ticket = work.add("Pick database")
    research = _research_decision(client, work)
    with transaction(app.state.engine) as db:
        svc = build_artifact_service(db, app.state.accounts.person, clock.now, FileService(store))
        rec = svc.create(
            work.id,
            {
                "name": "Use PostgreSQL",
                "kind": ArtifactKind.DECISION_RECORD,
                "address": "docs/decisions/0001-postgres.md",
                "content": "# Use PostgreSQL",
                "described_paths": ["src/database"],
                "links": {"tickets": [ticket["id"]], "decisions": [research]},
            },
            made_by="agent",
            state=ArtifactState.PROPOSED,
        )

    # Without write right, changed text is returned for manual copy and record stays proposed.
    blocked = client.post(
        f"/api/decision-records/{rec.id}/accept",
        json={"text": "# Use PostgreSQL 17", "can_write": False},
    )
    assert blocked.status_code == 200
    body = blocked.json()
    assert body["record"]["state"] == "proposed"
    assert body["needs_manual_copy"] is True
    assert body["copy_text"] == "# Use PostgreSQL 17"

    # Accepting cleanly with write access marks it accepted and immutable.
    accepted = client.post(
        f"/api/decision-records/{rec.id}/accept",
        json={"text": "# Use PostgreSQL 17", "can_write": True},
    )
    assert accepted.status_code == 200
    assert accepted.json()["record"]["state"] == "accepted"

    # Accepted record cannot be edited directly.
    edit = client.post(f"/api/artifacts/{rec.id}/versions", json={"content": "hack"})
    assert edit.status_code == 409

    # Replace keeps the old record accepted until the replacement is accepted.
    replaced = client.post(
        f"/api/decision-records/{rec.id}/replace",
        json={"name": "Use SQLite", "content": "# Use SQLite"},
    )
    assert replaced.status_code == 200
    pair = replaced.json()
    assert pair["replaced"]["state"] == "accepted"
    assert pair["replacement"]["replaces_id"] == rec.id
    assert pair["replacement"]["state"] == "proposed"

    # Accepting the replacement atomically marks the old record replaced.
    done = client.post(f"/api/decision-records/{pair['replacement']['id']}/accept", json={}).json()
    assert done["record"]["state"] == "accepted"
    old_after = client.get(f"/api/artifacts/{rec.id}").json()
    assert old_after["state"] == "replaced"
    assert old_after["replaced_by_id"] == pair["replacement"]["id"]

    # Another org gets 404.
    assert stranger.get(f"{work.path}/decision-records").status_code == 404
    assert (
        stranger.post(
            f"/api/decision-records/{rec.id}/send-back", json={"comment": "x"}
        ).status_code
        == 404
    )


def test_accepted_for_ticket_returns_at_most_five(work, app, clock, store):
    ticket = work.add("Big change")
    with transaction(app.state.engine) as db:
        person = app.state.accounts.person
        from research_bridge_server.files.service import FileService

        art_svc = build_artifact_service(db, person, clock.now, FileService(store))
        dr_svc = DecisionRecordService(
            db, person, clock.now, ProjectService(db, person, clock.now), art_svc
        )
        for i in range(7):
            rec = art_svc.create(
                work.id,
                {
                    "name": f"ADR {i}",
                    "kind": ArtifactKind.DECISION_RECORD,
                    "content": f"# ADR {i}",
                    "links": {"tickets": [ticket["id"]]},
                },
                state=ArtifactState.ACCEPTED,
            )
            assert rec.state is ArtifactState.ACCEPTED
        found = dr_svc.accepted_for_ticket(work.id, ticket["id"])
        assert len(found) == 5

        import os

        from research_bridge_server.artifacts.decision_records import (
            read_accepted_decision_records,
        )

        old = os.environ.get("FILES_DIR")
        os.environ["FILES_DIR"] = str(store.root)
        try:
            briefing = read_accepted_decision_records(
                db, person.organization_id, work.id, ticket["id"], set()
            )
        finally:
            if old is None:
                os.environ.pop("FILES_DIR", None)
            else:
                os.environ["FILES_DIR"] = old
        assert len(briefing) == 5
        assert briefing[0]["content"].startswith("# ADR ")


def test_sync_reads_repo_decisions_flags_duplicates_and_links_research_decision(client, app, store):
    class _FakeContents:
        def __init__(self) -> None:
            self.files = {
                "docs/decisions/0003-one.md": RepoFile(
                    "docs/decisions/0003-one.md", "# One", "sha1"
                ),
                "docs/decisions/0003-two.md": RepoFile(
                    "docs/decisions/0003-two.md", "# Two", "sha2"
                ),
            }

        def list_dir(self, owner, name, path, *, ref="", token=None):
            return list(self.files)

        def read_file(self, owner, name, path, *, ref="", token=None):
            return self.files[path]

    app.state.contents_client = _FakeContents()
    proj = client.post(
        "/api/projects",
        json={"name": "Both", "short_name": "DRB", "goal": "g", "kind": "both"},
    ).json()
    repo = client.post(
        f"/api/projects/{proj['id']}/repositories",
        json={"address": "octo/adr", "access": "read"},
    ).json()
    synced = client.post(
        f"/api/projects/{proj['id']}/decision-records/sync?repository_id={repo['id']}"
    )
    assert synced.status_code == 200
    body = synced.json()
    assert body["created"] == 2
    assert "3" in body["duplicate_numbers"]

    # Link a decision record to a research decision and verify both sides show the link.
    rdec = client.post(
        f"/api/projects/{proj['id']}/decisions",
        json={"text": "Use Postgres", "reason": "ACID guarantees"},
    ).json()
    rec = client.get(f"/api/projects/{proj['id']}/decision-records").json()[0]
    client.patch(f"/api/artifacts/{rec['id']}", json={"links": {"decisions": [rdec["id"]]}})
    shown = client.get(f"/api/decisions/{rdec['id']}").json()
    assert [entry["id"] for entry in shown["decision_records"]] == [rec["id"]]


def test_a_record_has_one_replacement_waiting_at_a_time(work, client, store):
    old = client.post(
        f"{work.path}/artifacts",
        json={"name": "old", "kind": "decision_record", "content": "# a"},
    ).json()
    replace_it = f"/api/decision-records/{old['id']}/replace"
    assert client.post(replace_it, json={"name": "new", "content": "# b"}).status_code == 200

    assert client.post(replace_it, json={"name": "other", "content": "# c"}).status_code == 409


class _Folder:
    """Stands for the repositories: the text of each file, by repository name."""

    def __init__(self) -> None:
        self.files: dict[str, dict[str, str]] = {}

    def list_dir(self, owner, name, path, *, ref="", token=None):
        found = [file for file in self.files[name] if file.startswith(f"{path}/")]
        if path and not found:
            raise GitHubError("not_found", "GitHub did not find it.")
        return found

    def read_file(self, owner, name, path, *, ref="", token=None):
        text = self.files[name][path]
        return RepoFile(path=path, content=text, sha=str(hash(text)))


@pytest.fixture
def folder(app, store) -> _Folder:
    app.state.contents_client = _Folder()
    return app.state.contents_client


def _sync(client, work, folder, name="a", **files):
    folder.files[name] = {f"docs/decisions/{file}.md": text for file, text in files.items()}
    known = client.get(f"{work.path}/repositories").json()
    repo = next((item for item in known if item["name"] == name), None)
    if repo is None:
        repo = client.post(f"{work.path}/repositories", json={"address": f"o/{name}"}).json()
    answer = client.post(f"{work.path}/decision-records/sync?repository_id={repo['id']}")
    assert answer.status_code == 200, answer.text
    return answer.json()


def _records(client, work) -> list[tuple[str, str, int]]:
    listed = client.get(f"{work.path}/decision-records").json()
    return sorted((item["name"], item["state"], item["version"]) for item in listed)


def test_only_numbered_files_are_read_and_a_missing_folder_is_empty(work, client, folder):
    assert _sync(client, work, folder, README="# About")["count"] == 0
    assert _sync(client, work, folder)["count"] == 0


def test_an_accepted_record_with_the_same_text_is_not_reported_as_changed(work, client, folder):
    new = {"name": "own", "kind": "decision_record", "content": "# O"}
    client.post(f"{work.path}/artifacts", json={**new, "address": "docs/decisions/0009-o.md"})

    assert _sync(client, work, folder, **{"0009-o": "# O"})["changed_on_github"] == []


def test_a_record_sent_back_waits_for_review_again_once_its_file_changes(work, client, folder):
    _sync(client, work, folder, **{"0001-a": "# First"})
    record = client.get(f"{work.path}/decision-records").json()[0]
    client.post(f"/api/decision-records/{record['id']}/send-back", json={"comment": "no"})

    _sync(client, work, folder, **{"0001-a": "# Second"})

    assert _records(client, work) == [("0001-a", "proposed", 2)]


def test_two_repositories_keep_their_own_record_of_the_same_name(work, client, folder):
    _sync(client, work, folder, "a", **{"0001-a": "# Server"})
    _sync(client, work, folder, "b", **{"0001-a": "# Web app"})
    _sync(client, work, folder, "a", **{"0001-a": "# Server"})

    assert _records(client, work) == [("0001-a", "proposed", 1), ("0001-a", "proposed", 1)]


def test_a_file_that_cannot_be_kept_is_named_and_the_others_are_read(work, client, folder):
    key = "ghp_" + "A" * 30

    answer = _sync(client, work, folder, **{"0004-key": key, "0005-ok": "# ok"})

    assert answer["count"] == 1
    assert answer["not_read"][0].startswith("docs/decisions/0004-key.md: ")
    assert key not in str(answer)

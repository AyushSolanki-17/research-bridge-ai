import importlib
from datetime import timedelta

import pytest
from test_agent_queue import mcp_session
from work import Work

from research_bridge_server.files.store import FileStore
from research_bridge_server.github import dependencies as github_dependencies
from research_bridge_server.github.contents_client import RepoFile
from research_bridge_server.templates.models import (
    Guideline,
    missing_headings,
    select_guidelines_within_budget,
)


@pytest.fixture
def work(client) -> Work:
    return Work(client)


@pytest.fixture
def store(app, tmp_path) -> FileStore:
    file_store = FileStore(tmp_path / "files")
    app.state.file_store = file_store
    return file_store


def test_six_default_templates_and_missing_parts_on_artifact_save(work, client, store):
    listed = client.get(f"{work.path}/templates").json()
    assert len(listed) == 6
    kinds = {t["kind"] for t in listed}
    assert kinds == {
        "decision_record",
        "spec",
        "handover",
        "report",
        "bug_report",
        "review_notes",
    }

    assert missing_headings("# Title\n\n## Goal\n", ["Goal", "Design", "Risks"]) == [
        "Design",
        "Risks",
    ]

    art = client.post(
        f"{work.path}/artifacts",
        json={"name": "Draft spec", "kind": "spec", "content": "# Title\n\n## Goal\nOnly goal"},
    )
    assert art.status_code == 201
    assert art.json()["missing_parts"] == ["Design", "Risks"]


def test_too_many_guidelines_capped_at_300_words():
    items = [
        Guideline("1", "p", "First", "word " * 180, "always"),
        Guideline("2", "p", "Second", "word " * 180, "always"),
        Guideline("3", "p", "Third", "short rule", "always"),
    ]
    chosen, truncated = select_guidelines_within_budget(items, max_words=300)
    assert truncated is True
    assert [g.id for g in chosen] == ["1", "3"]


def test_template_and_guideline_crud_and_org_isolation(work, client, stranger):
    tpl = client.post(
        f"{work.path}/templates",
        json={
            "name": "Repo ADR",
            "kind": "decision_record",
            "text": "## Context\n",
            "must_have": ["Context"],
            "lives_in": "docs/templates/adr.md",
        },
    ).json()
    assert tpl["lives_in"] == "docs/templates/adr.md"
    assert stranger.get(f"/api/templates/{tpl['id']}").status_code == 404
    assert stranger.patch(f"/api/templates/{tpl['id']}", json={"name": "x"}).status_code == 404
    assert stranger.delete(f"/api/templates/{tpl['id']}").status_code == 404

    updated = client.patch(f"/api/templates/{tpl['id']}", json={"text": "## Context\nUpdated"})
    assert updated.status_code == 200
    assert updated.json()["text"] == "## Context\nUpdated"
    assert client.delete(f"/api/templates/{tpl['id']}").status_code == 204

    g = client.post(
        f"{work.path}/guidelines",
        json={"name": "Short PRs", "text": "Keep diffs small.", "given_when": "code"},
    ).json()
    assert stranger.get(f"/api/guidelines/{g['id']}").status_code == 404
    assert client.patch(f"/api/guidelines/{g['id']}", json={"name": "Tiny PRs"}).status_code == 200
    assert client.delete(f"/api/guidelines/{g['id']}").status_code == 204


def test_overlong_guideline_and_invalid_template_refused_and_delete_all_stays_empty(
    work, client, store
):
    assert (
        client.post(
            f"{work.path}/guidelines",
            json={"name": "Too long", "text": "word " * 305},
        ).status_code
        == 422
    )
    assert (
        client.post(
            f"{work.path}/templates",
            json={"name": "", "kind": "nonsense", "text": ""},
        ).status_code
        == 422
    )
    defaults = client.get(f"{work.path}/templates").json()
    assert len(defaults) == 6
    # Saving an artifact bumps `used` on the matching template.
    spec = next(t for t in defaults if t["kind"] == "spec")
    client.post(
        f"{work.path}/artifacts",
        json={"name": "My spec", "kind": "spec", "content": "# Title\n\n## Goal\n"},
    )
    assert client.get(f"/api/templates/{spec['id']}").json()["used"] == 1

    for tpl in defaults:
        assert client.delete(f"/api/templates/{tpl['id']}").status_code == 204
    assert client.get(f"{work.path}/templates").json() == []


def test_sync_template_reads_changed_file_from_github(work, client, app):
    from research_bridge_server.github.contents_client import RepoFile

    class _FakeContents:
        def read_file(self, owner, name, path, *, ref="", token=None):
            return RepoFile(path=path, content="## Context\nUpdated from GitHub\n", sha="abc")

    app.state.contents_client = _FakeContents()
    repo = client.post(
        f"{work.path}/repositories", json={"address": "octo/tpl", "access": "read"}
    ).json()
    tpl = client.post(
        f"{work.path}/templates",
        json={
            "name": "ADR",
            "kind": "decision_record",
            "text": "## Context\nOld\n",
            "lives_in": "docs/templates/adr.md",
        },
    ).json()
    synced = client.post(f"/api/templates/{tpl['id']}/sync?repository_id={repo['id']}")
    assert synced.status_code == 200
    assert "Updated from GitHub" in synced.json()["text"]


def test_deleted_defaults_stay_deleted_after_a_restart(work, client):
    for item in client.get(f"{work.path}/templates").json():
        client.delete(f"/api/templates/{item['id']}")
    service_module = importlib.import_module("research_bridge_server.templates.service")
    importlib.reload(service_module)

    assert client.get(f"{work.path}/templates").json() == []


def test_the_defaults_are_there_when_the_first_template_is_the_persons_own(work, client, store):
    own = {"name": "Zed spec", "kind": "spec", "text": "# Z", "must_have": ["Scope", " "]}
    assert client.post(f"{work.path}/templates", json=own).json()["must_have"] == ["Scope"]

    assert len(client.get(f"{work.path}/templates").json()) == 7


def test_a_missing_part_is_shown_before_anyone_listed_the_templates(work, client, store):
    new = {"name": "s", "kind": "spec", "content": "# Title\n\n## Goal\n"}

    answer = client.post(f"{work.path}/artifacts", json=new).json()

    assert answer["missing_parts"] == ["Design", "Risks"]


def test_the_persons_newer_template_is_used_before_the_built_in_one(work, client, clock, store):
    client.get(f"{work.path}/templates")
    clock.now += timedelta(minutes=1)
    own = {"name": "Zed spec", "kind": "spec", "text": "# Z", "must_have": ["Scope"]}
    client.post(f"{work.path}/templates", json=own)
    new = {"name": "s", "kind": "spec", "content": "# Title\n"}

    assert client.post(f"{work.path}/artifacts", json=new).json()["missing_parts"] == ["Scope"]


@pytest.mark.parametrize("place", ["docs/templates/../../secret", "docs/templates/a.md?ref=x"])
def test_a_template_cannot_point_outside_the_templates_folder(work, client, place):
    new = {"name": "t", "kind": "spec", "text": "# T", "lives_in": place}

    assert client.post(f"{work.path}/templates", json=new).status_code == 422


async def test_an_agent_gets_the_template_as_the_repository_has_it_now(
    work, client, app, clock, monkeypatch
):
    class _Contents:
        def read_file(self, owner, name, path, *, ref="", token=None):
            return RepoFile(path=path, content="## Changed on GitHub\n", sha="abc")

    monkeypatch.setattr(github_dependencies, "HttpContentsClient", _Contents)
    client.get(f"{work.path}/templates")
    clock.now += timedelta(minutes=1)
    client.post(f"{work.path}/repositories", json={"address": "o/n"})
    own = {"name": "t", "kind": "spec", "text": "# Old", "lives_in": "docs/templates/spec.md"}
    client.post(f"{work.path}/templates", json=own)
    expires = (clock.now + timedelta(days=1)).isoformat()
    connection = {"name": "W", "project_ids": [work.id], "expires_at": expires}
    token = client.post("/api/agents/connections", json=connection).json()["token"]

    async with app.state.mcp.mcp.session_manager.run(), mcp_session(app, token=token) as session:
        answer = await session.call_tool("get_template", {"project_id": work.id, "kind": "spec"})

    assert "Changed on GitHub" in answer.content[0].text

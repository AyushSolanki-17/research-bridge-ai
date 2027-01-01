import pytest
from work import Work

from research_bridge_server.files.store import FileStore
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

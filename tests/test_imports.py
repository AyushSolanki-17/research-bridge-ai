import pytest
from work import Work

from research_bridge_server.github.exceptions import GitHubError
from research_bridge_server.github.models import RepoAccess, permissions_for


@pytest.fixture
def work(client) -> Work:
    return Work(client)


def test_markdown_import_repeat_changed_broken_row_and_sprint_milestone(work, client):
    md = (
        "| ID | Ticket | Side | Checks | Milestone |\n"
        "|---|---|---|---|---|\n"
        "| B-1 | Add login | engineering | Can sign in | Sprint A |\n"
        "| B-2 | Broken row |\n"
    )
    prev = client.post(
        f"{work.path}/imports/preview",
        json={"format": "markdown", "content": md, "milestone_mode": "sprint"},
    ).json()
    assert [r["source_key"] for r in prev["new"]] == ["B-1"]
    assert prev["problems"][0]["line"] == 4

    confirmed = client.post(f"/api/imports/{prev['id']}/confirm", json={}).json()
    assert confirmed == {"import_id": prev["id"], "created": 1, "updated": 0, "skipped": 0}
    assert "Sprint A" in work.sprints()

    # Second identical import classifies B-1 as already_here (no duplicate).
    repeat = client.post(
        f"{work.path}/imports/preview",
        json={"format": "markdown", "content": md},
    ).json()
    assert repeat["new"] == []
    assert [r["source_key"] for r in repeat["already_here"]] == ["B-1"]

    # Changed source row is classified as changed and not overwritten unless asked.
    changed_md = (
        "| ID | Ticket | Side | Checks | Milestone |\n"
        "|---|---|---|---|---|\n"
        "| B-1 | Add SSO login | engineering | SSO works | Sprint A |\n"
    )
    chg = client.post(
        f"{work.path}/imports/preview",
        json={"format": "markdown", "content": changed_md},
    ).json()
    assert [r["source_key"] for r in chg["changed"]] == ["B-1"]
    kept = client.post(
        f"/api/imports/{chg['id']}/confirm", json={"overwrite_changed": False}
    ).json()
    assert kept["updated"] == 0
    assert kept["skipped"] == 1
    assert work.titles() == ["Add login"]


def test_csv_import_duplicate_stale_preview_and_org_isolation(work, client, stranger):
    work.add("Existing task")
    csv_text = (
        "ID,Title,Side,Checks\nC-1,Existing task,engineering,Check\nC-2,Fresh task,engineering,Ok\n"
    )
    prev = client.post(
        f"{work.path}/imports/preview",
        json={"format": "csv", "content": csv_text},
    ).json()
    assert [r["source_key"] for r in prev["possible_duplicates"]] == ["C-1"]
    assert [r["source_key"] for r in prev["new"]] == ["C-2"]

    # Another org gets 404.
    assert (
        stranger.post(
            f"{work.path}/imports/preview", json={"format": "csv", "content": csv_text}
        ).status_code
        == 404
    )
    assert stranger.post(f"/api/imports/{prev['id']}/confirm", json={}).status_code == 404

    # Project changes after preview -> confirm refused with 409.
    work.add("Sneaky ticket")
    assert client.post(f"/api/imports/{prev['id']}/confirm", json={}).status_code == 409


def test_idless_rows_escaped_pipe_title_limit_and_github_epic_import(work, client, app):
    from research_bridge_server.github.models import GitHubIssue

    # Escaped pipe inside Markdown cell parses cleanly; 500-char title flagged.
    md = (
        "| Title | Description |\n"
        "|---|---|\n"
        r"| A \| B | Pipe ok |" + "\n"
        f"| {'X' * 500} | Too long |\n"
    )
    prev = client.post(
        f"{work.path}/imports/preview", json={"format": "markdown", "content": md}
    ).json()
    assert [r["title"] for r in prev["new"]] == ["A | B"]
    assert prev["problems"][0]["line"] == 4

    # Rows without IDs keep stable identity when a new row is inserted above.
    c1 = client.post(
        f"{work.path}/imports/preview", json={"format": "csv", "content": "title\nGamma\n"}
    ).json()
    client.post(f"/api/imports/{c1['id']}/confirm", json={})
    c2 = client.post(
        f"{work.path}/imports/preview", json={"format": "csv", "content": "title\nZeta\nGamma\n"}
    ).json()
    assert [r["title"] for r in c2["new"]] == ["Zeta"]
    assert [r["title"] for r in c2["already_here"]] == ["Gamma"]
    assert c2["changed"] == []

    # Editing a ticket after preview causes confirm to return 409.
    gamma = next(t for t in client.get(f"{work.path}/tickets").json() if t["title"] == "Gamma")
    work.change(gamma, title="Gamma edited")
    assert client.post(f"/api/imports/{c2['id']}/confirm", json={}).status_code == 409

    # GitHub Issues import creates epics when milestone_mode='epic'.
    class _FakeIssuesGH:
        def fetch_pull_request(self, owner, name, number, token):
            raise NotImplementedError

        def fetch_open_issues(self, owner, name, token):
            return [GitHubIssue(number=12, title="GH issue", body="Details", milestone="Phase 1")]

    app.state.github_client = _FakeIssuesGH()
    repo = client.post(
        f"{work.path}/repositories", json={"address": "octo/plan", "access": "read"}
    ).json()
    gp = client.post(
        f"{work.path}/imports/preview",
        json={"repository_id": repo["id"], "milestone_mode": "epic"},
    ).json()
    assert [r["source_key"] for r in gp["new"]] == ["github:octo/plan#12"]
    assert client.post(f"/api/imports/{gp['id']}/confirm", json={}).json()["created"] == 1
    epics = client.get(f"{work.path}/epics").json()
    assert any(e["title"] == "Phase 1" for e in epics)


def test_a_csv_field_that_is_too_large_is_a_clear_refusal(work, client):
    content = "ID,Title,Description\nA,one," + "x" * 200_000 + "\n"

    answer = client.post(f"{work.path}/imports/preview", json={"format": "csv", "content": content})

    assert answer.status_code == 422


def test_overwriting_keeps_the_checks_a_person_wrote_when_the_source_has_none(work, client):
    def preview(title):
        body = {"format": "csv", "content": f"ID,Title\nA,{title}\n"}
        return client.post(f"{work.path}/imports/preview", json=body).json()

    client.post(f"/api/imports/{preview('one')['id']}/confirm", json={})
    ticket = client.get(f"{work.path}/tickets").json()[0]
    work.change(ticket, checks=["A person wrote this"])
    again = preview("one renamed")

    client.post(f"/api/imports/{again['id']}/confirm", json={"overwrite_changed": True})

    shown = work.show(ticket)
    assert shown["title"] == "one renamed"
    assert "A person wrote this" in str(shown["checks"])


def test_the_suggested_token_can_read_issues():
    assert "issues:read" in permissions_for(RepoAccess.READ)


def test_a_refused_token_is_a_clear_answer_not_a_crash(work, client, app):
    class _Refused:
        def fetch_open_issues(self, owner, name, token):
            raise GitHubError("unauthorized", "GitHub refused the token.")

    app.state.github_client = _Refused()
    repo = client.post(f"{work.path}/repositories", json={"address": "o/n"}).json()

    answer = client.post(f"{work.path}/imports/preview", json={"repository_id": repo["id"]})

    assert answer.status_code == 502
    assert "refused the token" in answer.json()["detail"]

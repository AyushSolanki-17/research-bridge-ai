import pytest
from work import Work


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

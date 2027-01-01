from datetime import UTC, datetime, timedelta
from uuid import uuid4

import httpx
import pytest
from work import Work

from research_bridge_server.database.engine import transaction
from research_bridge_server.database.tables.runs import runs_table
from research_bridge_server.github.exceptions import GitHubError
from research_bridge_server.github.github_client import (
    HttpGitHubClient,
    PullRequestSnapshot,
    summarize_checks,
)
from research_bridge_server.github.models import CheckItem, ChecksState, PullRequestState


class FakeGitHub:
    def __init__(self) -> None:
        self.snapshots: dict[tuple[str, str, int], PullRequestSnapshot] = {}
        self.error: GitHubError | None = None
        self.calls: int = 0
        self.last_token: str | None = None

    def fetch_pull_request(
        self, owner: str, name: str, number: int, token: str | None
    ) -> PullRequestSnapshot:
        self.calls += 1
        self.last_token = token
        if self.error is not None:
            raise self.error
        return self.snapshots[(owner, name, number)]


@pytest.fixture
def work(client) -> Work:
    return Work(client)


@pytest.fixture
def fake_gh(app) -> FakeGitHub:
    fake = FakeGitHub()
    app.state.github_client = fake
    app.state.secrets_key = "test-secret-key-for-fernet"
    return fake


def _snap(
    number: int = 1,
    state: PullRequestState = PullRequestState.OPEN,
    checks: ChecksState = ChecksState.PASSED,
    sha: str = "abc123",
    commits: tuple[str, ...] = ("abc123",),
) -> PullRequestSnapshot:
    detail = (CheckItem("ci", checks),) if checks is not ChecksState.NOT_KNOWN else ()
    return PullRequestSnapshot(
        number=number,
        title="Add feature",
        branch="feat/demo",
        state=state,
        checks_state=checks,
        checks_detail=detail,
        head_sha=sha,
        commits=commits,
    )


def test_summarize_checks_never_reports_missing_as_passed():
    assert summarize_checks([]) is ChecksState.NOT_KNOWN
    assert summarize_checks([CheckItem("a", ChecksState.PASSED)]) is ChecksState.PASSED
    assert summarize_checks([CheckItem("a", ChecksState.RUNNING)]) is ChecksState.RUNNING
    assert summarize_checks([CheckItem("a", ChecksState.FAILED)]) is ChecksState.FAILED
    assert (
        summarize_checks(
            [CheckItem("a", ChecksState.PASSED), CheckItem("b", ChecksState.NOT_KNOWN)]
        )
        is ChecksState.NOT_KNOWN
    )


def test_repository_encrypts_token_and_never_returns_it(work, client, app, fake_gh):
    app.state.secrets_key = ""
    no_key = client.post(
        f"{work.path}/repositories",
        json={"address": "octo/demo", "access": "read", "token": "ghp_secret"},
    )
    assert no_key.status_code == 422

    app.state.secrets_key = "my-strong-key"
    created = client.post(
        f"{work.path}/repositories",
        json={"address": "https://github.com/octo/demo", "access": "read", "token": "ghp_secret"},
    )
    assert created.status_code == 201
    repo = created.json()
    assert repo["has_token"] is True
    assert "token" not in repo
    assert "ghp_secret" not in created.text
    assert "commit_statuses:read" in repo["required_permissions"]
    assert "contents:write" not in repo["required_permissions"]

    listed = client.get(f"{work.path}/repositories").json()
    assert len(listed) == 1
    assert listed[0]["owner"] == "octo"
    assert listed[0]["name"] == "demo"
    # Different letter case is the same repository -> 409.
    dup = client.post(f"{work.path}/repositories", json={"address": "Octo/Demo", "access": "read"})
    assert dup.status_code == 409


def test_two_tickets_in_same_sprint_part_share_one_pr_and_caller_cannot_pick_part(
    work, client, fake_gh
):
    client.post(f"{work.path}/repositories", json={"address": "octo/demo", "access": "read"})
    sprint = work.add_sprint("Shared")
    t1 = work.add("First", sprint_id=sprint["id"])
    t2 = work.add("Second", sprint_id=sprint["id"])
    client.post(f"/api/sprints/{sprint['id']}/start")
    fake_gh.snapshots[("octo", "demo", 7)] = _snap(number=7)
    fake_gh.snapshots[("octo", "demo", 8)] = _snap(number=8)

    r1 = client.post(
        f"/api/tickets/{t1['id']}/pull-requests",
        json={"url": "https://github.com/octo/demo/pull/7"},
    )
    r2 = client.post(
        f"/api/tickets/{t2['id']}/pull-requests",
        json={"url": "https://github.com/octo/demo/pull/7"},
    )
    assert r1.status_code == 201
    assert r2.status_code == 201
    assert r1.json()["part_number"] == 1
    assert r2.json()["part_number"] == 1

    # Linking a second PR with caller-supplied part_number=7 is still refused.
    clash = client.post(
        f"/api/tickets/{t2['id']}/pull-requests",
        json={"url": "https://github.com/octo/demo/pull/8", "part_number": 7},
    )
    assert clash.status_code == 409


def test_commit_statuses_non_json_and_403_on_checks_are_handled():
    import httpx

    from research_bridge_server.github.github_client import HttpGitHubClient

    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path == "/repos/o/r/pulls/1":
            return httpx.Response(
                200,
                json={"title": "Keep me", "state": "open", "head": {"ref": "b", "sha": "abc"}},
            )
        if path.endswith("/check-runs"):
            return httpx.Response(403, json={"message": "Forbidden"})
        if path.endswith("/status"):
            return httpx.Response(200, json={"statuses": [{"context": "ci", "state": "failure"}]})
        if path.endswith("/commits"):
            return httpx.Response(200, text="<html>not json</html>")
        return httpx.Response(404)

    gh = HttpGitHubClient(transport=httpx.MockTransport(handler))
    snap = gh.fetch_pull_request("o", "r", 1, token=None)
    assert snap.title == "Keep me"
    assert snap.state is PullRequestState.OPEN
    assert snap.checks_state is ChecksState.FAILED
    assert snap.commits == ()


def test_actions_workflow_runs_show_checks_when_check_runs_return_403():
    import httpx

    from research_bridge_server.github.github_client import HttpGitHubClient

    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path == "/repos/o/priv/pulls/1":
            return httpx.Response(
                200,
                json={"title": "Private PR", "state": "open", "head": {"ref": "b", "sha": "s1"}},
            )
        if path.endswith("/check-runs"):
            return httpx.Response(403, json={"message": "Resource not accessible"})
        if path.endswith("/status"):
            return httpx.Response(200, json={"statuses": [], "total_count": 0})
        if path.endswith("/actions/runs"):
            return httpx.Response(
                200,
                json={
                    "workflow_runs": [
                        {"name": "CI", "status": "completed", "conclusion": "success"}
                    ]
                },
            )
        if path.endswith("/commits"):
            return httpx.Response(200, json=[])
        return httpx.Response(404)

    gh = HttpGitHubClient(transport=httpx.MockTransport(handler))
    snap = gh.fetch_pull_request("o", "priv", 1, token="ghp_" + "test")
    assert snap.title == "Private PR"
    assert snap.checks_state is ChecksState.PASSED
    assert snap.checks_detail[0].name == "CI"


def test_pr_states_refresh_failure_keeps_last_state_and_merged_is_not_done(
    work, client, clock, fake_gh
):
    fake_value = "ghp_" + "abc"
    client.post(
        f"{work.path}/repositories",
        json={"address": "octo/demo", "access": "read", "token": fake_value},
    )
    sprint = work.add_sprint("S1")
    ticket = work.add("Build it", sprint_id=sprint["id"])
    fake_gh.snapshots[("octo", "demo", 7)] = _snap(
        number=7, state=PullRequestState.OPEN, checks=ChecksState.RUNNING
    )

    linked = client.post(
        f"/api/tickets/{ticket['id']}/pull-requests",
        json={"url": "https://github.com/octo/demo/pull/7", "part_number": 1},
    )
    assert linked.status_code == 201
    pr = linked.json()
    assert fake_gh.last_token == fake_value
    assert pr["checks_state"] == "running"
    assert pr["state"] == "open"

    # Second PR for same sprint part and repo requires replace=true.
    dup = client.post(
        f"/api/tickets/{ticket['id']}/pull-requests",
        json={"url": "https://github.com/octo/demo/pull/8", "part_number": 1},
    )
    assert dup.status_code == 409

    # Advance clock past 1 minute -> GET refreshes automatically.
    fake_gh.snapshots[("octo", "demo", 7)] = _snap(
        number=7, state=PullRequestState.MERGED, checks=ChecksState.PASSED
    )
    clock.now += timedelta(seconds=90)
    refreshed = client.get(f"/api/tickets/{ticket['id']}/pull-requests").json()[0]
    assert refreshed["state"] == "merged"
    assert refreshed["checks_state"] == "passed"
    # Merged does NOT mark the ticket Done.
    assert client.get(f"/api/tickets/{ticket['id']}").json()["state"] == "todo"

    # Refused token and rate limit keep last known state and return age_seconds.
    clock.now += timedelta(seconds=120)
    for kind, msg in [("auth_refused", "Token refused"), ("rate_limited", "Limit reached")]:
        fake_gh.error = GitHubError(kind, msg)
        after = client.post(f"/api/pull-requests/{pr['id']}/refresh").json()
        assert after["state"] == "merged"
        assert after["checks_state"] == "passed"
        assert after["last_error"] == msg
        assert after["age_seconds"] >= 120.0


def test_deleted_repository_and_commit_with_two_runs_and_org_isolation(
    work, client, stranger, app, fake_gh
):
    repo = client.post(
        f"{work.path}/repositories",
        json={"address": "octo/runs", "access": "read"},
    ).json()
    ticket = work.add("Run ticket")
    sha = "deadbeef1234"
    fake_gh.snapshots[("octo", "runs", 3)] = _snap(number=3, sha=sha, commits=(sha,))
    pr = client.post(
        f"/api/tickets/{ticket['id']}/pull-requests",
        json={"url": "https://github.com/octo/runs/pull/3"},
    ).json()

    org_id = app.state.accounts.person.organization_id
    now = datetime.now(UTC)
    with transaction(app.state.engine) as db:
        for num in (1, 2):
            db.execute(
                runs_table.insert().values(
                    id=str(uuid4()),
                    organization_id=org_id,
                    project_id=work.id,
                    number=num,
                    state="finished",
                    ticket_id=ticket["id"],
                    commit=sha,
                    sent_by="sent_by_script",
                    started_at=now,
                    last_signal_at=now,
                    created_by="person",
                    created_at=now,
                )
            )

    lookup = client.get(f"/api/commits/{repo['id']}/{sha}").json()
    assert lookup["ticket_id"] == ticket["id"]
    assert lookup["pull_request_id"] == pr["id"]
    assert [r["number"] for r in lookup["runs"]] == [1, 2]

    # Another organization sees nothing.
    assert stranger.get(f"{work.path}/repositories").status_code == 404
    assert stranger.get(f"/api/commits/{repo['id']}/{sha}").status_code == 404
    assert stranger.delete(f"/api/repositories/{repo['id']}").status_code == 404
    assert stranger.post(f"/api/pull-requests/{pr['id']}/refresh").status_code == 404

    # Deleting the repository cascades its pull requests.
    assert client.delete(f"/api/repositories/{repo['id']}").status_code == 204
    assert client.get(f"/api/tickets/{ticket['id']}/pull-requests").json() == []
    assert client.post(f"/api/pull-requests/{pr['id']}/refresh").status_code == 404


def _github_with_check_pages(pages: list[list[dict]]) -> httpx.MockTransport:
    def answer(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/check-runs"):
            page = int(request.url.params.get("page", "1"))
            total = sum(len(entries) for entries in pages)
            return httpx.Response(200, json={"total_count": total, "check_runs": pages[page - 1]})
        if request.url.path.endswith("/commits"):
            return httpx.Response(200, json=[])
        return httpx.Response(200, json={"state": "open", "head": {"sha": "abc", "ref": "b"}})

    return httpx.MockTransport(answer)


def test_a_failed_check_on_a_later_page_is_not_reported_as_passed():
    passed = {"name": "ok", "status": "completed", "conclusion": "success"}
    failed = {"name": "bad", "status": "completed", "conclusion": "failure"}
    transport = _github_with_check_pages([[passed] * 100, [failed]])

    snapshot = HttpGitHubClient(transport=transport).fetch_pull_request("o", "n", 1, None)

    assert snapshot.checks_state is ChecksState.FAILED


def test_a_failed_status_on_a_later_page_is_not_reported_as_passed():
    passed = {"context": "ok", "state": "success"}
    failed = {"context": "bad", "state": "failure"}

    def answer(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/status"):
            page = int(request.url.params.get("page", "1"))
            entries = [passed] * 100 if page == 1 else [failed]
            return httpx.Response(200, json={"total_count": 101, "statuses": entries})
        if request.url.path.endswith("/check-runs"):
            return httpx.Response(200, json={"total_count": 0, "check_runs": []})
        if request.url.path.endswith("/commits"):
            return httpx.Response(200, json=[])
        return httpx.Response(200, json={"state": "open", "head": {"sha": "abc", "ref": "b"}})

    client = HttpGitHubClient(transport=httpx.MockTransport(answer))

    assert client.fetch_pull_request("o", "n", 1, None).checks_state is ChecksState.FAILED


def test_known_commits_are_kept_when_github_cannot_list_them(work, client, fake_gh, clock):
    client.post(f"{work.path}/repositories", json={"address": "o/n"})
    ticket = work.add("t")
    fake_gh.snapshots[("o", "n", 1)] = _snap()
    link = client.post(
        f"/api/tickets/{ticket['id']}/pull-requests",
        json={"url": "https://github.com/o/n/pull/1"},
    ).json()
    fake_gh.snapshots[("o", "n", 1)] = _snap(commits=())

    refreshed = client.post(f"/api/pull-requests/{link['id']}/refresh").json()

    assert refreshed["commits"] == ["abc123"]


def _actions_only(pages: dict[int, list[dict]], total: int) -> HttpGitHubClient:
    def answer(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path.endswith("/check-runs"):
            return httpx.Response(403, json={})
        if path.endswith("/status"):
            return httpx.Response(200, json={"statuses": [], "total_count": 0})
        if path.endswith("/actions/runs"):
            page = int(request.url.params.get("page", "1"))
            return httpx.Response(
                200, json={"total_count": total, "workflow_runs": pages.get(page, [])}
            )
        if path.endswith("/commits"):
            return httpx.Response(200, json=[])
        return httpx.Response(200, json={"state": "open", "head": {"sha": "abc", "ref": "b"}})

    return HttpGitHubClient(transport=httpx.MockTransport(answer))


def _run(name: str, conclusion: str) -> dict:
    return {"name": name, "event": "push", "status": "completed", "conclusion": conclusion}


def test_a_failed_workflow_on_a_later_page_is_not_reported_as_passed():
    passed = [_run(f"ci-{number}", "success") for number in range(100)]
    github = _actions_only({1: passed, 2: [_run("late", "failure")]}, 101)

    assert github.fetch_pull_request("o", "n", 1, None).checks_state is ChecksState.FAILED


def test_only_the_newest_run_of_a_workflow_counts():
    github = _actions_only({1: [_run("ci", "success"), _run("ci", "cancelled")]}, 2)

    assert github.fetch_pull_request("o", "n", 1, None).checks_state is ChecksState.PASSED

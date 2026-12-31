"""Tests for structured agent work records and project activity feed."""

from datetime import timedelta

from test_agent_queue import _call_json, _create_connection, _queue_ticket, mcp_session
from work import Work


async def test_failed_check_html_runs_and_two_attempts_are_recorded(app, client, stranger, clock):
    work = Work(client, kind="engineering")
    ticket = work.add(title="Fix flaky parser")
    conn = _create_connection(client, [work.id], clock)
    task = _queue_ticket(client, work, ticket, branch="fix-flaky-parser")

    async with (
        app.state.mcp.mcp.session_manager.run(),
        mcp_session(app, token=conn["token"]) as session,
    ):
        # Attempt 1: taken and given back.
        _call_json(
            await session.call_tool(
                "take_task",
                {"task_id": task["id"], "agent": "First", "model": "model-1", "computer": "box-a"},
            )
        )
        _call_json(
            await session.call_tool(
                "give_back_task", {"task_id": task["id"], "reason": "Switching agent"}
            )
        )

        clock.now += timedelta(minutes=10)
        mark = clock.now.isoformat()

        # Attempt 2: attach run via add_progress, refuse report without checks, then report.
        _call_json(
            await session.call_tool(
                "take_task",
                {"task_id": task["id"], "agent": "Second", "model": "model-2", "computer": "box-b"},
            )
        )
        _call_json(
            await session.call_tool(
                "add_progress",
                {"task_id": task["id"], "note": "Started run", "runs": ["run-101"]},
            )
        )

        no_checks = await session.call_tool(
            "report_result", {"task_id": task["id"], "summary": "Done without checks"}
        )
        assert no_checks.is_error

        html_text = "<script>alert('xss')</script> Summary"
        _call_json(
            await session.call_tool(
                "report_result",
                {
                    "task_id": task["id"],
                    "summary": html_text,
                    "checks": [{"name": "pytest", "result": "failed", "note": "1 edge case"}],
                    "commits": ["abc1234"],
                    "problems": "Edge case fails on empty input",
                    "not_done": ["Empty input handling"],
                    "runs": ["run-102"],
                    "artifacts": ["coverage.xml"],
                    "pull_requests": ["https://example.org/pr/1"],
                },
            )
        )

    _assert_recorded_attempts(client, ticket["id"], html_text)
    activity_all = client.get(f"{work.path}/agent-activity").json()
    assert len(activity_all) >= 3
    activity_after = client.get(f"{work.path}/agent-activity", params={"after": mark}).json()
    assert all(item["agent"] == "Second" for item in activity_after)

    assert stranger.get(f"/api/tickets/{ticket['id']}/work").status_code == 404
    assert stranger.get(f"{work.path}/agent-activity").status_code == 404


def _assert_recorded_attempts(client, ticket_id: str, html_text: str) -> None:
    work_res = client.get(f"/api/tickets/{ticket_id}/work")
    assert work_res.status_code == 200
    attempts = work_res.json()["attempts"]
    assert len(attempts) == 2
    assert attempts[0]["agent"] == "First"
    assert attempts[0]["status"] == "given_back"
    assert attempts[1]["agent"] == "Second"
    assert attempts[1]["model"] == "model-2"
    assert attempts[1]["summary"] == html_text
    assert attempts[1]["checks"] == [{"name": "pytest", "result": "failed", "note": "1 edge case"}]
    assert attempts[1]["commits"] == ["abc1234"]
    assert attempts[1]["not_done"] == ["Empty input handling"]
    assert attempts[1]["runs"] == ["run-101", "run-102"]
    assert attempts[1]["source"] == "reported by the agent"


async def test_report_enforces_text_and_commit_limits(app, client, clock):
    work = Work(client, kind="engineering")
    ticket = work.add(title="Limit checks")
    conn = _create_connection(client, [work.id], clock)
    task = _queue_ticket(client, work, ticket)

    async with (
        app.state.mcp.mcp.session_manager.run(),
        mcp_session(app, token=conn["token"]) as session,
    ):
        _call_json(
            await session.call_tool(
                "take_task", {"task_id": task["id"], "agent": "Worker", "model": "m1"}
            )
        )
        too_long = await session.call_tool(
            "report_result",
            {
                "task_id": task["id"],
                "summary": "x" * 10_001,
                "no_checks_reason": "docs only",
            },
        )
        assert too_long.is_error
        assert "10000" in too_long.content[0].text

        too_many_commits = await session.call_tool(
            "report_result",
            {
                "task_id": task["id"],
                "summary": "ok",
                "no_checks_reason": "docs only",
                "commits": [f"c{i}" for i in range(201)],
            },
        )
        assert too_many_commits.is_error
        assert "200" in too_many_commits.content[0].text

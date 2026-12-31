"""Tests for person review (approve/send_back), comments, and home decisions order."""

from datetime import timedelta

from test_agent_queue import _call_json, _create_connection, _queue_ticket, mcp_session
from work import Work


async def test_send_back_comment_reaches_next_agent_and_approve_warns_without_blocking(
    app, client, stranger, clock
):
    work = Work(client, kind="engineering")
    ticket = work.add(title="Review flow")
    conn = _create_connection(client, [work.id], clock)
    task = _queue_ticket(client, work, ticket)

    async with (
        app.state.mcp.mcp.session_manager.run(),
        mcp_session(app, token=conn["token"]) as session,
    ):
        _call_json(
            await session.call_tool(
                "take_task", {"task_id": task["id"], "agent": "A", "model": "m1"}
            )
        )
        _call_json(
            await session.call_tool(
                "report_result",
                {
                    "task_id": task["id"],
                    "summary": "First try",
                    "checks": [{"name": "tests", "result": "failed", "note": "1 fail"}],
                },
            )
        )

        # Sending back without a comment is refused.
        refused = client.post(
            f"/api/tickets/{ticket['id']}/review",
            json={"decision": "send_back", "comment": "", "version": work.show(ticket)["version"]},
        )
        assert refused.status_code == 422

        # Old version is refused.
        stale = client.post(
            f"/api/tickets/{ticket['id']}/review",
            json={"decision": "send_back", "comment": "Fix it", "version": 1},
        )
        assert stale.status_code == 409

        # Person adds an earlier comment, then sends back with a newer comment.
        client.post(f"/api/tickets/{ticket['id']}/comments", json={"text": "Earlier note"})
        clock.now += timedelta(minutes=1)
        sent_back = client.post(
            f"/api/tickets/{ticket['id']}/review",
            json={
                "decision": "send_back",
                "comment": "Please fix the failing test.",
                "version": work.show(ticket)["version"],
            },
        )
        assert sent_back.status_code == 200
        assert sent_back.json()["task_state"] == "queued"
        assert sent_back.json()["warnings"]

        # Next agent reads newest comment first, then earlier comments and reports.
        _call_json(
            await session.call_tool(
                "take_task", {"task_id": task["id"], "agent": "B", "model": "m2"}
            )
        )
        details = _call_json(await session.call_tool("read_task", {"task_id": task["id"]}))
        assert details["latest_comment"] == "Please fix the failing test."
        assert details["comments"][0]["text"] == "Earlier note"
        assert details["reports"][0]["summary"] == "First try"

        _call_json(
            await session.call_tool(
                "report_result",
                {
                    "task_id": task["id"],
                    "summary": "Fixed",
                    "checks": [{"name": "tests", "result": "failed", "note": "still warned"}],
                },
            )
        )

    # Approve succeeds even with a failed check warning.
    approved = client.post(
        f"/api/tickets/{ticket['id']}/review",
        json={
            "decision": "approve",
            "comment": "Accepted with known issue",
            "version": work.show(ticket)["version"],
        },
    )
    assert approved.status_code == 200
    assert approved.json()["ticket_state"] == "done"
    assert approved.json()["task_state"] == "approved"
    assert any("Failed checks" in w for w in approved.json()["warnings"])

    assert stranger.get(f"/api/tickets/{ticket['id']}/comments").status_code == 404
    assert (
        stranger.post(
            f"/api/tickets/{ticket['id']}/review",
            json={"decision": "approve", "comment": "", "version": 1},
        ).status_code
        == 404
    )


async def test_no_mcp_tool_can_mark_ticket_done(app, client, clock):
    work = Work(client, kind="engineering")
    conn = _create_connection(client, [work.id], clock)
    async with (
        app.state.mcp.mcp.session_manager.run(),
        mcp_session(app, token=conn["token"]) as session,
    ):
        for tool in ("review_ticket", "approve_ticket", "mark_done", "set_state"):
            result = await session.call_tool(tool, {"decision": "approve"})
            assert result.is_error


async def test_home_decisions_orders_reviews_and_questions_oldest_first(app, client, clock):
    work = Work(client, kind="engineering")
    t1 = work.add(title="First ticket")
    t2 = work.add(title="Second ticket")
    conn = _create_connection(client, [work.id], clock)
    task = _queue_ticket(client, work, t1)

    async with (
        app.state.mcp.mcp.session_manager.run(),
        mcp_session(app, token=conn["token"]) as session,
    ):
        _call_json(
            await session.call_tool(
                "take_task", {"task_id": task["id"], "agent": "A", "model": "m1"}
            )
        )
        _call_json(
            await session.call_tool(
                "ask_question", {"task_id": task["id"], "question": "Oldest question"}
            )
        )

    clock.now += timedelta(minutes=5)
    work.move_through(t2, "in_progress", "review")

    decisions = client.get("/api/home/decisions").json()
    assert len(decisions) == 2
    assert decisions[0]["kind"] == "question"
    assert decisions[0]["text"] == "Oldest question"
    assert decisions[1]["kind"] == "review"
    assert decisions[1]["ticket_id"] == t2["id"]


def test_home_decisions_includes_flagged_claims(client):
    work = Work(client, kind="both")
    claim = client.post(f"{work.path}/claims", json={"text": "Unsupported claim"}).json()
    # A claim with no proofs is flagged (or accept without proof).
    client.patch(
        f"/api/claims/{claim['id']}",
        json={"state": "accepted", "version": claim["version"]},
    )
    decisions = client.get("/api/home/decisions").json()
    flagged = [item for item in decisions if item["kind"] == "flagged_claim"]
    assert len(flagged) == 1
    assert flagged[0]["title"] == "Unsupported claim"

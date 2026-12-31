"""Tests for clash prevention, worktree hints, no_news recovery, and sprint queueing."""

from datetime import timedelta

from test_agent_queue import _call_json, _create_connection, _queue_ticket, mcp_session
from work import Work


async def test_branch_has_no_ticket_number_and_read_task_gives_worktree_command(app, client, clock):
    work = Work(client, kind="engineering")
    ticket = work.add(title="Improve CSV parser")
    conn = _create_connection(client, [work.id], clock)
    task = _queue_ticket(client, work, ticket)

    assert task["ticket"]["key"].lower() not in task["branch"].lower()
    assert "improve-csv-parser" in task["branch"]

    async with (
        app.state.mcp.mcp.session_manager.run(),
        mcp_session(app, token=conn["token"]) as session,
    ):
        details = _call_json(await session.call_tool("read_task", {"task_id": task["id"]}))
        assert details["branch"] == task["branch"]
        assert "git worktree add" in details["worktree_command"]


async def test_overlapping_files_warn_both_tasks_without_blocking(app, client, clock):
    work = Work(client, kind="engineering")
    t1 = work.add(title="Task one")
    t2 = work.add(title="Task two")
    conn1 = _create_connection(client, [work.id], clock)
    conn2 = _create_connection(client, [work.id], clock)
    task1 = _queue_ticket(client, work, t1, repository="org/app")
    task2 = _queue_ticket(client, work, t2, repository="org/app")

    async with (
        app.state.mcp.mcp.session_manager.run(),
        mcp_session(app, token=conn1["token"]) as s1,
        mcp_session(app, token=conn2["token"]) as s2,
    ):
        _call_json(
            await s1.call_tool("take_task", {"task_id": task1["id"], "agent": "A", "model": "m1"})
        )
        _call_json(
            await s2.call_tool("take_task", {"task_id": task2["id"], "agent": "B", "model": "m2"})
        )
        _call_json(
            await s1.call_tool(
                "add_progress",
                {"task_id": task1["id"], "note": "Editing", "changed_files": ["src/app.py"]},
            )
        )
        prog2 = _call_json(
            await s2.call_tool(
                "add_progress",
                {"task_id": task2["id"], "note": "Also editing", "changed_files": ["src/app.py"]},
            )
        )
        assert any("src/app.py" in w for w in prog2["warnings"])

    fetched1 = client.get(f"/api/tasks/{task1['id']}").json()
    fetched2 = client.get(f"/api/tasks/{task2['id']}").json()
    assert any("src/app.py" in w for w in fetched1["file_warnings"])
    assert any("src/app.py" in w for w in fetched2["file_warnings"])


async def test_no_news_take_back_refuses_old_agent_and_keeps_commits(app, client, clock):
    work = Work(client, kind="engineering")
    ticket = work.add(title="Abandoned task")
    conn_old = _create_connection(client, [work.id], clock)
    conn_new = _create_connection(client, [work.id], clock)
    task = _queue_ticket(client, work, ticket)

    async with (
        app.state.mcp.mcp.session_manager.run(),
        mcp_session(app, token=conn_old["token"]) as old_session,
        mcp_session(app, token=conn_new["token"]) as new_session,
    ):
        _call_json(
            await old_session.call_tool(
                "take_task", {"task_id": task["id"], "agent": "Old", "model": "m1"}
            )
        )
        _call_json(
            await old_session.call_tool(
                "add_progress",
                {"task_id": task["id"], "note": "Committed WIP", "commits": ["deadbeef"]},
            )
        )

        clock.now += timedelta(hours=2, minutes=5)
        assert client.get(f"/api/tasks/{task['id']}").json()["state"] == "no_news"

        assert client.post(f"/api/tasks/{task['id']}/take-back").status_code == 200

        # New agent takes over.
        _call_json(
            await new_session.call_tool(
                "take_task", {"task_id": task["id"], "agent": "New", "model": "m2"}
            )
        )

        # Old agent returns and is refused.
        refused = await old_session.call_tool(
            "add_progress", {"task_id": task["id"], "note": "Back again"}
        )
        assert refused.is_error
        assert "another agent" in refused.content[0].text.lower()

    attempts = client.get(f"/api/tickets/{ticket['id']}/work").json()["attempts"]
    assert len(attempts) == 2
    assert attempts[0]["commits"] == ["deadbeef"]
    assert attempts[0]["status"] == "taken_back"


async def test_sprint_queue_allows_dependent_ticket_when_need_is_in_review(app, client, clock):
    work = Work(client, kind="engineering")
    sprint = work.add_sprint("Sprint A")
    t1 = work.add(title="Base work", sprint_id=sprint["id"])
    t2 = work.add(title="Follow-up", sprint_id=sprint["id"], needs=[t1["id"]])
    conn = _create_connection(client, [work.id], clock)

    queued = client.post(
        f"{work.path}/tasks",
        json={"sprint_id": sprint["id"], "repository": "org/app"},
    )
    assert queued.status_code == 201
    by_ticket = {item["ticket"]["id"]: item for item in queued.json()}
    assert set(by_ticket.keys()) == {t1["id"], t2["id"]}

    # While t1 is still todo, t2 cannot be taken.
    async with (
        app.state.mcp.mcp.session_manager.run(),
        mcp_session(app, token=conn["token"]) as session,
    ):
        blocked = await session.call_tool(
            "take_task", {"task_id": by_ticket[t2["id"]]["id"], "agent": "A", "model": "m1"}
        )
        assert blocked.is_error

        # Once t1 is in review (same sprint), t2 can be taken.
        work.move_through(t1, "in_progress", "review")
        taken = _call_json(
            await session.call_tool(
                "take_task", {"task_id": by_ticket[t2["id"]]["id"], "agent": "A", "model": "m1"}
            )
        )
        assert taken["state"] == "taken"

"""Rules of the agent queue that protect the person's work and each agent's own task."""

import json
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Barrier

from test_accounts import server_app, server_db, server_env, setup_code  # noqa: F401
from test_accounts_safety import _client, owner  # noqa: F401
from test_agent_queue import _call_json, _create_connection, _queue_ticket, mcp_session
from test_people import _invite_and_accept
from work import Work

from research_bridge_server.projects.purge import purge_expired_projects

PASSED = [{"name": "tests", "result": "passed"}]


async def _take(session, task_id: str, agent: str = "A") -> str:
    """Take a task and return the attempt_id."""
    answer = await session.call_tool(
        "take_task", {"task_id": task_id, "agent": agent, "model": "m"}
    )
    return _call_json(answer)["attempt_id"]


async def _report(session, task_id: str, **extra) -> dict:
    args = {"task_id": task_id, "summary": "Done.", "checks": PASSED, **extra}
    return _call_json(await session.call_tool("report_result", args))


def _task(client, task_id: str) -> dict:
    return client.get(f"/api/tasks/{task_id}").json()


async def test_an_old_attempt_is_refused_after_the_task_is_taken_again(app, client, clock):
    work = Work(client, kind="engineering")
    task = _queue_ticket(client, work, work.add())

    async with app.state.mcp.mcp.session_manager.run(), mcp_session(app) as session:
        old = await _take(session, task["id"], "Old")
        assert client.post(f"/api/tasks/{task['id']}/take-back").status_code == 200
        new = await _take(session, task["id"], "New")

        for tool, args in (
            ("add_progress", {"note": "late"}),
            ("ask_question", {"question": "late?"}),
            ("report_result", {"summary": "late", "checks": PASSED}),
            ("give_back_task", {}),
        ):
            call = {"task_id": task["id"], "attempt_id": old, **args}
            refused = await session.call_tool(tool, call)
            assert refused.is_error, tool
            assert "Stop work" in refused.content[0].text

        assert new != old
        assert _task(client, task["id"])["agent"] == "New"


async def test_only_the_holder_uses_up_an_answer(app, client, clock):
    work = Work(client, kind="engineering")
    task = _queue_ticket(client, work, work.add())
    holder = _create_connection(client, [work.id], clock)
    reader = _create_connection(client, [work.id], clock)

    async with (
        app.state.mcp.mcp.session_manager.run(),
        mcp_session(app, token=holder["token"]) as session,
    ):
        await _take(session, task["id"])
        asked = _call_json(
            await session.call_tool("ask_question", {"task_id": task["id"], "question": "Which?"})
        )
        path = f"/api/agent-questions/{asked['question_id']}/answer"
        assert client.post(path, json={"answer": "Blue"}).status_code == 200
        assert client.post(path, json={"answer": "Red"}).status_code == 409

        async with mcp_session(app, token=reader["token"]) as other:
            await other.call_tool("read_task", {"task_id": task["id"]})
        progress = await session.call_tool(
            "add_progress", {"task_id": task["id"], "note": "Going on"}
        )
        assert _call_json(progress)["answers"][0]["answer"] == "Blue"
        read = _call_json(await session.call_tool("read_task", {"task_id": task["id"]}))
        assert read["answers"][0]["answer"] == "Blue"
        assert read["latest_comment"] is None


async def test_commits_from_progress_stay_after_the_report(app, client, clock):
    work = Work(client, kind="engineering")
    task = _queue_ticket(client, work, work.add())

    async with app.state.mcp.mcp.session_manager.run(), mcp_session(app) as session:
        await _take(session, task["id"])
        await session.call_tool(
            "add_progress", {"task_id": task["id"], "note": "n", "commits": ["aaa"]}
        )
        await _report(session, task["id"], commits=["bbb"])

    assert _task(client, task["id"])["attempts"][0]["commits"] == ["aaa", "bbb"]


async def test_a_sprint_ticket_started_ahead_still_reaches_review(app, client, clock):
    work = Work(client, kind="engineering")
    sprint = work.add_sprint("One")
    first = work.add(title="First", sprint_id=sprint["id"])
    second = work.add(title="Second", sprint_id=sprint["id"], needs=[first["id"]])
    path = f"{work.path}/tasks"
    assert client.post(path, json={"sprint_id": sprint["id"], "branch": "b"}).status_code == 422
    assert client.post(path, json={"sprint_id": "missing"}).status_code == 404
    tasks = client.post(path, json={"sprint_id": sprint["id"]}).json()
    by_ticket = {item["ticket"]["id"]: item["id"] for item in tasks}

    async with app.state.mcp.mcp.session_manager.run(), mcp_session(app) as session:
        await _take(session, by_ticket[first["id"]])
        await _report(session, by_ticket[first["id"]])
        await _take(session, by_ticket[second["id"]])
        assert work.show(second)["state"] == "in_progress"
        await _report(session, by_ticket[second["id"]])

    assert work.show(second)["state"] == "review"


def test_only_work_that_can_be_done_is_queued_or_reviewed(client):
    work = Work(client, kind="engineering")
    done = work.add(title="Done already")
    work.finish(done)
    assert client.post(f"{work.path}/tasks", json={"ticket_id": done["id"]}).status_code == 409

    todo = work.add(title="Not started")
    body = {"decision": "send_back", "comment": "No", "version": todo["version"]}
    assert client.post(f"/api/tickets/{todo['id']}/review", json=body).status_code == 409
    assert work.show(todo)["state"] == "todo"


def test_a_branch_must_be_a_plain_name_and_has_no_ticket_number(client):
    work = Work(client, kind="engineering")
    ticket = work.add(title=f"Fix {work.short_name}-12 parser")
    path = f"{work.path}/tasks"
    for branch in ("x; rm -rf ~", "-f", "a..b", "$(id)", "a/", "a b"):
        refused = client.post(path, json={"ticket_id": ticket["id"], "branch": branch})
        assert refused.status_code == 422, branch

    queued = client.post(path, json={"ticket_id": ticket["id"]}).json()[0]
    assert queued["branch"].startswith("fix-parser-")

    other = work.add(title="Other")
    same = {"ticket_id": other["id"], "branch": queued["branch"]}
    assert client.post(path, json=same).status_code == 409


def test_tickets_queued_at_once_make_one_task(client):
    work = Work(client, kind="engineering")
    ticket = work.add()
    ready = Barrier(5)

    def queue(_: int) -> int:
        ready.wait(timeout=10)
        return len(client.post(f"{work.path}/tasks", json={"ticket_id": ticket["id"]}).json())

    with ThreadPoolExecutor(5) as pool:
        assert sorted(pool.map(queue, range(5))) == [0, 0, 0, 0, 1]


async def test_a_person_moving_the_ticket_moves_its_task(app, client, clock):
    work = Work(client, kind="engineering")
    ticket = work.add()
    task = _queue_ticket(client, work, ticket)

    async with app.state.mcp.mcp.session_manager.run(), mcp_session(app) as session:
        await _take(session, task["id"])
        await _report(session, task["id"])
        work.move_through(ticket, "in_progress")
        assert _task(client, task["id"])["state"] == "queued"
        await _take(session, task["id"])
        await _report(session, task["id"])
        work.move_through(ticket, "done")
        assert _task(client, task["id"])["state"] == "approved"


async def test_a_question_of_an_ended_attempt_leaves_the_home_page(app, client, clock):
    work = Work(client, kind="engineering")
    task = _queue_ticket(client, work, work.add())

    async with app.state.mcp.mcp.session_manager.run(), mcp_session(app) as session:
        await _take(session, task["id"])
        await session.call_tool("ask_question", {"task_id": task["id"], "question": "Old?"})
        client.post(f"/api/tasks/{task['id']}/take-back")
        assert client.get("/api/home/decisions").json() == []
        clock.pass_days(1)
        await _take(session, task["id"])
        assert client.get("/api/home/decisions").json() == []


def test_a_turned_off_part_hides_its_tasks_only(client):
    work = Work(client, kind="both")
    _queue_ticket(client, work, work.add())
    other = Work(client, kind="engineering")
    shown = _queue_ticket(client, other, other.add())
    work.turn_to("research")

    queue = client.get("/api/agents/queue")
    assert queue.status_code == 200
    assert [item["id"] for item in queue.json()] == [shown["id"]]


async def test_wrong_values_over_mcp_are_refused_with_a_reason(app, client, clock):
    work = Work(client, kind="engineering")
    task = _queue_ticket(client, work, work.add())

    async with app.state.mcp.mcp.session_manager.run(), mcp_session(app) as session:
        long_name = {"task_id": task["id"], "agent": "a" * 201, "model": "m"}
        assert (await session.call_tool("take_task", long_name)).is_error
        await _take(session, task["id"])
        for tool, args in (
            ("ask_question", {"question": "q" * 10_001}),
            ("give_back_task", {"reason": "r" * 10_001}),
            ("add_progress", {"note": "n", "commits": [str(n) for n in range(201)]}),
            ("add_progress", {"note": "n", "changed_files": ["f" * 10_001]}),
        ):
            refused = await session.call_tool(tool, {"task_id": task["id"], **args})
            assert refused.is_error, tool
            assert "at most" in refused.content[0].text.lower()
        unsavable = await session.call_tool(
            "add_progress", {"task_id": task["id"], "note": "a\x00b"}
        )
        assert "cannot be saved" in unsavable.content[0].text


async def test_overlap_is_found_without_a_repository_and_against_work_in_review(app, client, clock):
    work = Work(client, kind="engineering")
    path = f"{work.path}/tasks"
    first = client.post(path, json={"ticket_id": work.add(title="a")["id"]}).json()[0]
    second = client.post(path, json={"ticket_id": work.add(title="b")["id"]}).json()[0]

    async with app.state.mcp.mcp.session_manager.run(), mcp_session(app) as session:
        await _take(session, first["id"])
        await _report(session, first["id"], changed_files=["./src/app.py"])
        await _take(session, second["id"])
        progress = await session.call_tool(
            "add_progress",
            {"task_id": second["id"], "note": "n", "changed_files": ["src/app.py"]},
        )
        assert _call_json(progress)["warnings"]

    assert _task(client, first["id"])["file_warnings"]


async def test_accepting_one_suggestion_many_times_at_once_makes_one_record(app, client, clock):
    work = Work(client, kind="research")
    ticket = work.add(side="research")
    task = _queue_ticket(client, work, ticket)

    async with app.state.mcp.mcp.session_manager.run(), mcp_session(app) as session:
        await _take(session, task["id"], "Reader")
        suggested = _call_json(
            await session.call_tool("suggest_claim", {"task_id": task["id"], "text": "Claim"})
        )
    ready = Barrier(4)

    def accept(_: int) -> int:
        ready.wait(timeout=10)
        return client.post(f"/api/suggestions/{suggested['id']}/accept", json={}).status_code

    with ThreadPoolExecutor(4) as pool:
        assert sorted(pool.map(accept, range(4))) == [200, 409, 409, 409]
    claims = client.get(f"{work.path}/claims").json()
    assert [claim["suggested_by"] for claim in claims] == ["Reader (m)"]


async def test_a_project_with_agent_work_can_be_deleted_for_good(app, client, clock):
    work = Work(client, kind="both")
    ticket = work.add()
    task = _queue_ticket(client, work, ticket)

    async with app.state.mcp.mcp.session_manager.run(), mcp_session(app) as session:
        await _take(session, task["id"])
        await session.call_tool("suggest_claim", {"task_id": task["id"], "text": "Claim"})
        await session.call_tool("ask_question", {"task_id": task["id"], "question": "Q?"})
        await _report(session, task["id"])
    client.post(f"/api/tickets/{ticket['id']}/comments", json={"text": "Seen"})
    name = {"short_name": work.short_name}
    assert client.request("DELETE", work.path, json=name).status_code == 200
    assert client.get("/api/agents/queue").json() == []

    clock.pass_days(31)
    assert work.id in purge_expired_projects(app.state.engine, clock.now)


def test_removing_a_person_ends_their_agent_tokens(server_app, owner):  # noqa: F811
    other_id, other = _invite_and_accept(owner, server_app, "Eve", "eve@lab.example", "owner")
    project = {"name": "P", "short_name": "TOK", "goal": "g", "kind": "engineering"}
    project_id = other.post("/api/projects", json=project).json()["id"]
    created = other.post(
        "/api/agents/connections",
        json={"name": "a", "project_ids": [project_id], "expires_at": "2099-01-01T00:00:00Z"},
    )
    assert created.status_code == 201, created.text

    assert owner.delete(f"/api/people/{other_id}").status_code == 204

    connections = owner.get("/api/agents/connections").json()
    assert connections[0]["revoked_at"] is not None


async def test_a_scripts_run_is_listed_under_the_task_and_quiet_runs_wait_for_the_person(
    app, client, clock
):
    work = Work(client, kind="engineering")
    ticket = work.add()
    task = _queue_ticket(client, work, ticket)
    start = {
        "run_id": "run-of-a-script",
        "number": 1,
        "kind": "start",
        "target": ticket["key"],
        "task_id": task["id"],
    }
    record = {"body": {"stringValue": json.dumps(start)}}

    async with app.state.mcp.mcp.session_manager.run(), mcp_session(app) as session:
        await _take(session, task["id"])
        key = client.post(f"{work.path}/script-keys", json={"name": "k"}).json()["secret"]
        sent = client.post(
            "/api/otlp/v1/logs",
            json={"resourceLogs": [{"scopeLogs": [{"logRecords": [record]}]}]},
            headers={"Authorization": f"Bearer {key}"},
        )
        assert sent.status_code == 200, sent.text
        assert _task(client, task["id"])["attempts"][0]["runs"] == ["run-of-a-script"]

        clock.pass_days(1)
        kinds = [item["kind"] for item in client.get("/api/home/decisions").json()]
        assert "quiet_run" in kinds

        await _report(session, task["id"])
    client.post("/api/runs/run-of-a-script/invalidate", json={"reason": "Wrong data"})
    body = {"decision": "approve", "version": work.show(ticket)["version"]}
    answer = client.post(f"/api/tickets/{ticket['id']}/review", json=body).json()
    assert any("not valid" in warning for warning in answer["warnings"])


def test_flagged_claims_are_ordered_by_age_and_withdrawn_ones_are_left_out(client, clock):
    work = Work(client, kind="research")
    claims = f"{work.path}/claims"
    old = client.post(claims, json={"text": "Old claim"}).json()
    clock.pass_days(2)
    client.post(claims, json={"text": "New claim"})

    titles = [item["title"] for item in client.get("/api/home/decisions").json()]
    assert titles == ["Old claim", "New claim"]
    dates = [item["date"] for item in client.get("/api/home/decisions").json()]
    assert dates[0] < dates[1]

    change = {"state": "withdrawn", "version": old["version"]}
    assert client.patch(f"/api/claims/{old['id']}", json=change).status_code == 200
    titles = [item["title"] for item in client.get("/api/home/decisions").json()]
    assert titles == ["New claim"]


async def test_only_the_named_agent_can_take_a_task_kept_for_it(app, client):
    work = Work(client, kind="engineering")
    ticket = work.add()
    task = client.post(
        f"{work.path}/tasks", json={"ticket_id": ticket["id"], "for_agent": "Codex"}
    ).json()[0]

    async with app.state.mcp.mcp.session_manager.run(), mcp_session(app) as session:
        other = {"task_id": task["id"], "agent": "Claude", "model": "m"}
        refused = await session.call_tool("take_task", other)
        assert refused.is_error
        assert "for Codex" in refused.content[0].text
        taken = await session.call_tool("take_task", {**other, "agent": "codex"})
        assert not taken.is_error
    assert client.patch(f"/api/tasks/{task['id']}", json={"for_agent": None}).status_code == 409


async def test_with_a_token_the_connections_name_decides_not_the_given_name(app, client, clock):
    work = Work(client, kind="engineering")
    ticket = work.add()
    task = client.post(
        f"{work.path}/tasks", json={"ticket_id": ticket["id"], "for_agent": "Codex"}
    ).json()[0]
    expires = (clock.now + timedelta(days=1)).isoformat()
    tokens = {
        name: client.post(
            "/api/agents/connections",
            json={"name": name, "project_ids": [work.id], "expires_at": expires},
        ).json()["token"]
        for name in ("Claude", "Codex")
    }
    call = {"task_id": task["id"], "agent": "Codex", "model": "m"}

    async with app.state.mcp.mcp.session_manager.run():
        async with mcp_session(app, token=tokens["Claude"]) as session:
            assert (await session.call_tool("take_task", call)).is_error
        async with mcp_session(app, token=tokens["Codex"]) as session:
            assert not (await session.call_tool("take_task", {**call, "agent": "any"})).is_error

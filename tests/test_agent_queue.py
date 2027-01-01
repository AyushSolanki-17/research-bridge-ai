"""Tests for the agent queue REST API and MCP Streamable HTTP server."""

import asyncio
import json
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import timedelta

import httpx2
import pytest
from conftest import THIS_COMPUTER
from fastapi import FastAPI
from mcp.client.session import ClientSession
from mcp.client.streamable_http import streamable_http_client
from work import Work

from research_bridge_server.app import create_app
from research_bridge_server.core.config import AppMode

MCP_URL = "http://127.0.0.1:8000/mcp"


@asynccontextmanager
async def mcp_session(app: FastAPI, token: str | None = None) -> AsyncIterator[ClientSession]:
    """Open a real MCP ClientSession over Streamable HTTP against the FastAPI app."""
    headers = {"Authorization": f"Bearer {token}"} if token is not None else {}
    transport = httpx2.ASGITransport(app=app, client=THIS_COMPUTER)
    async with (
        httpx2.AsyncClient(
            transport=transport, base_url="http://127.0.0.1:8000", headers=headers
        ) as http_client,
        streamable_http_client(MCP_URL, http_client=http_client) as (read, write),
        ClientSession(read, write) as session,
    ):
        await session.initialize()
        _keep_attempt_ids(session)
        yield session


_NEEDS_ATTEMPT = ("add_progress", "ask_question", "report_result", "give_back_task", "suggest_")


def _keep_attempt_ids(session: ClientSession) -> None:
    """Do what an agent does: keep the attempt_id from take_task and send it back."""
    attempts: dict[str, str] = {}
    send = session.call_tool

    async def call_tool(name: str, arguments: dict | None = None):
        args = dict(arguments or {})
        if name.startswith(_NEEDS_ATTEMPT):
            args.setdefault("attempt_id", attempts.get(args.get("task_id", ""), "none"))
        result = await send(name, args)
        if name == "take_task" and not result.is_error:
            attempts[args["task_id"]] = json.loads(result.content[0].text)["attempt_id"]
        return result

    session.call_tool = call_tool


def _call_json(result) -> dict | list:
    assert not result.is_error, f"Unexpected MCP tool error: {result.content}"
    text = result.content[0].text
    return json.loads(text)


def _create_connection(client, project_ids: list[str], clock, *, days: int = 30) -> dict:
    expires_at = (clock.now + timedelta(days=days)).isoformat()
    response = client.post(
        "/api/agents/connections",
        json={"name": "Worker", "project_ids": project_ids, "expires_at": expires_at},
    )
    assert response.status_code == 201, response.text
    return response.json()


def _queue_ticket(client, work: Work, ticket: dict, **extra) -> dict:
    body = {
        "ticket_id": ticket["id"],
        "repository": "org/repo",
        "attachments": ["README.md"],
        **extra,
    }
    response = client.post(f"{work.path}/tasks", json=body)
    assert response.status_code == 201, response.text
    return response.json()[0]


async def test_agent_full_lifecycle_through_real_mcp_client(app, client, clock):
    work = Work(client, kind="engineering")
    ticket = work.add(
        title="Build parser",
        description="Parse input safely",
        reason="Needed for import",
        checks=("Unit tests pass",),
    )
    conn = _create_connection(client, [work.id], clock)
    task = _queue_ticket(client, work, ticket)

    async with (
        app.state.mcp.mcp.session_manager.run(),
        mcp_session(app, token=conn["token"]) as session,
    ):
        listed = _call_json(await session.call_tool("list_tasks", {}))["tasks"]
        assert len(listed) == 1
        assert listed[0]["id"] == task["id"]
        assert listed[0]["state"] == "queued"

        taken = _call_json(
            await session.call_tool(
                "take_task",
                {"task_id": task["id"], "agent": "Worker", "model": "gemini-test"},
            )
        )
        assert taken["state"] == "taken"
        assert taken["attempt_id"]

        details = _call_json(await session.call_tool("read_task", {"task_id": task["id"]}))
        _assert_task_details(details)

        progress = _call_json(
            await session.call_tool(
                "add_progress", {"task_id": task["id"], "note": "Drafted parser"}
            )
        )
        assert progress["saved"] is True

        asked = _call_json(
            await session.call_tool(
                "ask_question",
                {"task_id": task["id"], "question": "Should empty lines be skipped?"},
            )
        )
        assert asked["state"] == "asking"
        _assert_question_on_home(client, "Should empty lines be skipped?")

        ans = client.post(
            f"/api/agent-questions/{asked['question_id']}/answer",
            json={"answer": "Yes, skip empty lines."},
        )
        assert ans.status_code == 200
        assert ans.json()["state"] == "taken"
        assert not _home_questions(client)

        next_call = _call_json(
            await session.call_tool("add_progress", {"task_id": task["id"], "note": "Resuming"})
        )
        assert next_call["answers"][0]["answer"] == "Yes, skip empty lines."

        reported = _call_json(
            await session.call_tool(
                "report_result",
                {
                    "task_id": task["id"],
                    "summary": "Parser implemented.",
                    "checks": [{"name": "unit tests", "result": "passed", "note": "all green"}],
                },
            )
        )
        assert reported["state"] == "in_review"
        assert reported["ticket_state"] == "review"

    assert work.show(ticket)["state"] == "review"


def _assert_task_details(details: dict) -> None:
    assert details["goal"] == "Parse input safely"
    assert details["checks"] == ["Unit tests pass"]
    assert details["reason"] == "Needed for import"
    assert details["repository"] == "org/repo"
    assert details["attachments"] == ["README.md"]
    assert details["left_out"]


def _home_questions(client) -> list[dict]:
    home = client.get("/api/home").json()
    return [item for item in home["needs_decision"] if item["kind"] == "question"]


def _assert_question_on_home(client, text: str) -> None:
    questions = _home_questions(client)
    assert len(questions) == 1
    assert questions[0]["text"] == text


async def test_two_agents_taking_same_task_at_once_has_one_winner(app, client, clock):
    work = Work(client, kind="engineering")
    ticket = work.add(title="Race test")
    conn1 = _create_connection(client, [work.id], clock)
    conn2 = _create_connection(client, [work.id], clock)
    task = _queue_ticket(client, work, ticket)

    async def try_take(token: str, agent: str):
        async with mcp_session(app, token=token) as session:
            return await session.call_tool(
                "take_task", {"task_id": task["id"], "agent": agent, "model": "model-x"}
            )

    async with app.state.mcp.mcp.session_manager.run():
        r1, r2 = await asyncio.gather(
            try_take(conn1["token"], "Agent A"),
            try_take(conn2["token"], "Agent B"),
        )

    errors = [r for r in (r1, r2) if r.is_error]
    winners = [r for r in (r1, r2) if not r.is_error]
    assert len(winners) == 1
    assert len(errors) == 1
    assert "cannot be taken" in errors[0].content[0].text.lower()


async def test_wrong_task_and_project_outside_token_are_refused(app, client, clock):
    work_allowed = Work(client, kind="engineering")
    work_hidden = Work(client, kind="engineering")
    hidden_ticket = work_hidden.add(title="Secret ticket")
    hidden_task = _queue_ticket(client, work_hidden, hidden_ticket)
    conn = _create_connection(client, [work_allowed.id], clock)

    async with (
        app.state.mcp.mcp.session_manager.run(),
        mcp_session(app, token=conn["token"]) as session,
    ):
        listed = _call_json(await session.call_tool("list_tasks", {}))["tasks"]
        assert listed == []

        outside_filter = await session.call_tool("list_tasks", {"project_id": work_hidden.id})
        assert outside_filter.is_error
        assert "does not allow access" in outside_filter.content[0].text.lower()

        wrong_task = await session.call_tool("read_task", {"task_id": "nonexistent-task"})
        assert wrong_task.is_error
        assert "no such task" in wrong_task.content[0].text.lower()

        hidden_read = await session.call_tool("read_task", {"task_id": hidden_task["id"]})
        assert hidden_read.is_error


async def test_cancelled_and_expired_tokens_are_refused(app, client, clock):
    work = Work(client, kind="engineering")
    conn = _create_connection(client, [work.id], clock, days=1)

    delete_res = client.delete(f"/api/agents/connections/{conn['id']}")
    assert delete_res.status_code == 204

    transport = httpx2.ASGITransport(app=app, client=THIS_COMPUTER)
    async with app.state.mcp.mcp.session_manager.run():
        async with httpx2.AsyncClient(
            transport=transport,
            base_url="http://127.0.0.1:8000",
            headers={"Authorization": f"Bearer {conn['token']}"},
        ) as http_client:
            response = await http_client.post(
                "/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "ping"}
            )
            assert response.status_code == 401
            assert "cancelled" in response.json()["detail"].lower()

        conn2 = _create_connection(client, [work.id], clock, days=1)
        clock.pass_days(2)
        async with httpx2.AsyncClient(
            transport=transport,
            base_url="http://127.0.0.1:8000",
            headers={"Authorization": f"Bearer {conn2['token']}"},
        ) as http_client:
            response = await http_client.post(
                "/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "ping"}
            )
            assert response.status_code == 401
            assert "expired" in response.json()["detail"].lower()


async def test_server_mode_requires_agent_token(product_database, clock):
    server_app = create_app(
        {
            "APP_MODE": AppMode.SERVER.value,
            "DATABASE_URL": str(product_database.render_as_string(hide_password=False)),
            "PUBLIC_URL": "http://127.0.0.1:8000",
        }
    )
    server_app.state.clock = lambda: clock.now
    try:
        transport = httpx2.ASGITransport(app=server_app, client=THIS_COMPUTER)
        async with (
            server_app.state.mcp.mcp.session_manager.run(),
            httpx2.AsyncClient(
                transport=transport, base_url="http://127.0.0.1:8000"
            ) as http_client,
        ):
            response = await http_client.post(
                "/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "ping"}
            )
            assert response.status_code == 401
    finally:
        server_app.state.engine.dispose()


async def test_forbidden_actions_are_not_exposed_as_mcp_tools(app, client, clock):
    work = Work(client, kind="engineering")
    conn = _create_connection(client, [work.id], clock)
    allowed = {
        "list_tasks",
        "take_task",
        "read_task",
        "add_progress",
        "ask_question",
        "report_result",
        "give_back_task",
        "get_research_context",
        "get_paper",
        "suggest_question",
        "suggest_decision",
        "suggest_paper",
        "suggest_claim",
        "list_artifacts",
        "read_artifact",
        "save_artifact",
        "get_template",
        "get_guidelines",
    }
    async with (
        app.state.mcp.mcp.session_manager.run(),
        mcp_session(app, token=conn["token"]) as session,
    ):
        tools = await session.list_tools()
        names = {tool.name for tool in tools.tools}
        assert names == allowed

        for forbidden in (
            "mark_done",
            "approve_ticket",
            "answer_question",
            "accept_claim",
            "accept_evidence",
            "accept_decision",
            "delete_ticket",
            "delete_project",
            "change_permissions",
        ):
            result = await session.call_tool(forbidden, {})
            assert result.is_error


async def test_no_news_after_two_hours_and_take_back(app, client, clock):
    work = Work(client, kind="engineering")
    ticket = work.add(title="Stalled work")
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

    clock.now += timedelta(hours=2, minutes=1)
    fetched = client.get(f"/api/tasks/{task['id']}").json()
    assert fetched["state"] == "no_news"

    taken_back = client.post(f"/api/tasks/{task['id']}/take-back")
    assert taken_back.status_code == 200
    assert taken_back.json()["state"] == "queued"
    assert taken_back.json()["agent"] is None


def test_another_organization_sees_and_changes_nothing(client, stranger, clock):
    work = Work(client, kind="engineering")
    ticket = work.add(title="Private work")
    task = _queue_ticket(client, work, ticket)
    conn = _create_connection(client, [work.id], clock)

    assert stranger.get("/api/agents/queue").json() == []
    assert stranger.get(f"/api/tasks/{task['id']}").status_code == 404
    assert stranger.post(f"/api/tasks/{task['id']}/take-back").status_code == 404
    assert stranger.get("/api/agents/connections").json() == []
    assert stranger.delete(f"/api/agents/connections/{conn['id']}").status_code == 404


@pytest.mark.parametrize("tool", ["get_template", "get_guidelines"])
async def test_template_tools_refuse_a_project_outside_the_token(app, client, clock, tool):
    work_allowed = Work(client, kind="engineering")
    work_hidden = Work(client, kind="engineering")
    conn = _create_connection(client, [work_allowed.id], clock)

    async with (
        app.state.mcp.mcp.session_manager.run(),
        mcp_session(app, token=conn["token"]) as session,
    ):
        refused = await session.call_tool(tool, {"project_id": work_hidden.id, "kind": "report"})
        assert refused.is_error
        assert "does not allow access" in refused.content[0].text.lower()

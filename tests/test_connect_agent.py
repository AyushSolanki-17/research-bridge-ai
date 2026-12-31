"""Tests for agent setup instructions, repo connector, and connection test route."""

import json
from datetime import timedelta

import httpx2
import pytest
from conftest import THIS_COMPUTER
from work import Work

from research_bridge_server.agents.setup_text import (
    CHECKED_ON,
    SECTION_START,
    apply_changes,
    plan_repo_connect,
)


@pytest.mark.parametrize(
    ("agent", "expected_file", "has_command"),
    [
        ("claude-code", ".mcp.json", True),
        ("codex", "~/.codex/config.toml", True),
        ("antigravity", ".agents/mcp_config.json", False),
        ("cursor", ".cursor/mcp.json", False),
    ],
)
def test_setup_endpoint_returns_documented_instructions(client, agent, expected_file, has_command):
    response = client.get("/api/agents/setup", params={"agent": agent})
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["file"] == expected_file
    assert body["checked_on"] == CHECKED_ON
    assert "/mcp" in body["text"]
    assert bool(body["command"]) is has_command


async def test_connection_test_reports_never_called_then_last_seen(app, client, stranger, clock):
    work = Work(client, kind="engineering")
    expires = (clock.now + timedelta(days=7)).isoformat()
    created = client.post(
        "/api/agents/connections",
        json={"name": "Coder", "project_ids": [work.id], "expires_at": expires},
    ).json()

    before = client.get(f"/api/agents/connections/{created['id']}/test")
    assert before.status_code == 200
    assert before.json()["connected"] is False
    assert "never called" in before.json()["message"].lower()

    assert stranger.get(f"/api/agents/connections/{created['id']}/test").status_code == 404

    transport = httpx2.ASGITransport(app=app, client=THIS_COMPUTER)
    async with (
        app.state.mcp.mcp.session_manager.run(),
        httpx2.AsyncClient(
            transport=transport,
            base_url="http://127.0.0.1:8000",
            headers={"Authorization": f"Bearer {created['token']}"},
        ) as http_client,
    ):
        await http_client.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "ping"})

    after = client.get(f"/api/agents/connections/{created['id']}/test").json()
    assert after["connected"] is True
    assert after["last_seen_at"] is not None

    client.delete(f"/api/agents/connections/{created['id']}")
    revoked = client.get(f"/api/agents/connections/{created['id']}/test").json()
    assert revoked["connected"] is False
    assert "cancelled" in revoked["message"].lower()


URL = "http://127.0.0.1:8000/mcp"


def test_connect_empty_repo_twice_and_remove(tmp_path):
    url = "http://127.0.0.1:8000/mcp"
    changes = plan_repo_connect(tmp_path, "LDM", url)
    assert len(changes) == 2
    apply_changes(changes)

    mcp_data = json.loads((tmp_path / ".mcp.json").read_text(encoding="utf-8"))
    assert mcp_data["mcpServers"]["research-bridge"]["url"] == url
    agents_md = (tmp_path / "AGENTS.md").read_text(encoding="utf-8")
    assert "LDM" in agents_md
    assert SECTION_START in agents_md

    # Running a second time produces no changes.
    assert plan_repo_connect(tmp_path, "LDM", url) == []

    # Removing deletes the files we created when nothing else is in them.
    removals = plan_repo_connect(tmp_path, "LDM", url, remove=True)
    assert len(removals) == 2
    apply_changes(removals)
    assert not (tmp_path / ".mcp.json").exists()
    assert not (tmp_path / "AGENTS.md").exists()


def test_connect_preserves_existing_settings_and_instructions(tmp_path):
    existing_mcp = {"mcpServers": {"other": {"url": "https://other.example/mcp"}}}
    (tmp_path / ".mcp.json").write_text(json.dumps(existing_mcp), encoding="utf-8")
    (tmp_path / "AGENTS.md").write_text("# My Repo\n\nKeep this rule.\n", encoding="utf-8")

    url = "http://127.0.0.1:8000/mcp"
    apply_changes(plan_repo_connect(tmp_path, "LDM", url))

    mcp_data = json.loads((tmp_path / ".mcp.json").read_text(encoding="utf-8"))
    assert "other" in mcp_data["mcpServers"]
    assert "research-bridge" in mcp_data["mcpServers"]
    agents_md = (tmp_path / "AGENTS.md").read_text(encoding="utf-8")
    assert "Keep this rule." in agents_md
    assert "LDM" in agents_md

    apply_changes(plan_repo_connect(tmp_path, "LDM", url, remove=True))
    after_mcp = json.loads((tmp_path / ".mcp.json").read_text(encoding="utf-8"))
    assert list(after_mcp["mcpServers"].keys()) == ["other"]
    after_agents = (tmp_path / "AGENTS.md").read_text(encoding="utf-8")
    assert after_agents == "# My Repo\n\nKeep this rule.\n"


def test_connect_refuses_broken_mcp_json_without_changing_it(tmp_path):
    broken = "{ not valid json"
    path = tmp_path / ".mcp.json"
    path.write_text(broken, encoding="utf-8")

    with pytest.raises(ValueError, match="not valid JSON"):
        plan_repo_connect(tmp_path, "LDM", "http://127.0.0.1:8000/mcp")

    assert path.read_text(encoding="utf-8") == broken


def test_a_damaged_section_is_refused_and_no_text_is_lost(tmp_path):
    agents = tmp_path / "AGENTS.md"
    before = f"keep\n{SECTION_START}\nno end\n\nmy own notes\n"
    agents.write_text(before)
    for remove in (False, True):
        with pytest.raises(ValueError, match="damaged"):
            plan_repo_connect(tmp_path, "LDM", URL, remove=remove)
    assert agents.read_text() == before


def test_adding_and_removing_keeps_the_line_endings(tmp_path):
    agents = tmp_path / "AGENTS.md"
    agents.write_bytes(b"# Mine\r\n\r\nText.\r\n")
    apply_changes(plan_repo_connect(tmp_path, "LDM", URL))
    assert agents.read_bytes().count(b"\n") == agents.read_bytes().count(b"\r\n")
    apply_changes(plan_repo_connect(tmp_path, "LDM", URL, remove=True))
    assert agents.read_bytes() == b"# Mine\r\n\r\nText.\r\n"


def test_every_setup_sends_a_token(client):
    for agent in ("claude-code", "codex", "antigravity", "cursor"):
        setup = client.get("/api/agents/setup", params={"agent": agent}).json()
        assert "Bearer YOUR_TOKEN" in setup["text"] or "bearer_token_env_var" in setup["text"]

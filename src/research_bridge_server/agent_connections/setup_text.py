"""The commands and settings that connect each agent tool."""

import json
from dataclasses import dataclass
from enum import StrEnum

CHECKED_ON = "2026-12-31"
SERVER_NAME = "research-bridge"
TOKEN_PLACEHOLDER = "YOUR_TOKEN"  # noqa: S105 (the person puts their own here)
# Cursor does not pass on variables whose names end in _TOKEN, _KEY or _SECRET.
TOKEN_VARIABLE = "RESEARCH_BRIDGE_AUTH"  # noqa: S105 (a name, not a token)


class SetupAgent(StrEnum):
    """Supported agent tools that connect over Streamable HTTP MCP."""

    CLAUDE_CODE = "claude-code"
    CODEX = "codex"
    ANTIGRAVITY = "antigravity"
    CURSOR = "cursor"


@dataclass(frozen=True, slots=True)
class SetupInstruction:
    """Copy-ready instructions for connecting one agent."""

    command: str
    file: str
    text: str
    checked_on: str


def build_setup(agent: SetupAgent, mcp_url: str) -> SetupInstruction:
    """Return the documented command and settings text for connecting an agent.

    The person replaces YOUR_TOKEN with the token of a new connection. An empty command means the
    agent has none for this, so the text goes into the file.
    """
    url = mcp_url.rstrip("/")
    bearer = {"Authorization": f"Bearer {TOKEN_PLACEHOLDER}"}
    if agent is SetupAgent.CLAUDE_CODE:
        entry: dict[str, object] = {"type": "http", "url": url, "headers": bearer}
        command = (
            f"claude mcp add --transport http {SERVER_NAME} {url} "
            f'--header "Authorization: Bearer {TOKEN_PLACEHOLDER}"'
        )
        return _json_instruction(command, ".mcp.json", entry)
    if agent is SetupAgent.CODEX:
        command = f"codex mcp add {SERVER_NAME} --url {url} --bearer-token-env-var {TOKEN_VARIABLE}"
        text = (
            f'[mcp_servers.{SERVER_NAME}]\nurl = "{url}"\n'
            f'bearer_token_env_var = "{TOKEN_VARIABLE}"\n\n'
            f"# Set this where you start Codex:\n# export {TOKEN_VARIABLE}={TOKEN_PLACEHOLDER}\n"
        )
        return SetupInstruction(command, "~/.codex/config.toml", text, CHECKED_ON)
    if agent is SetupAgent.ANTIGRAVITY:
        # It reads no variables, so the token goes in the person's own file, not in a repository.
        entry = {"serverUrl": url, "headers": bearer}
        return _json_instruction("", "~/.gemini/config/mcp_config.json", entry)
    return _json_instruction("", ".cursor/mcp.json", cursor_entry(url))


def claude_entry(url: str) -> dict[str, object]:
    """The settings of Claude Code, which reads the token from a variable."""
    headers = {"Authorization": f"Bearer ${{{TOKEN_VARIABLE}:-}}"}
    return {"type": "http", "url": url, "headers": headers}


def cursor_entry(url: str) -> dict[str, object]:
    """The settings of Cursor, which reads the token from a variable."""
    return {"url": url, "headers": {"Authorization": f"Bearer ${{env:{TOKEN_VARIABLE}}}"}}


def _json_instruction(command: str, file: str, entry: dict[str, object]) -> SetupInstruction:
    text = json.dumps({"mcpServers": {SERVER_NAME: entry}}, indent=2)
    return SetupInstruction(command, file, text, CHECKED_ON)

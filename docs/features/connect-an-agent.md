# Connect an agent

Connect Claude Code, Codex, Antigravity, or Cursor to the `/mcp` endpoint with one command or
config snippet, and check whether the agent has called the server.

## How it works

- [`agents/setup_text.py`](../../src/research_bridge_server/agents/setup_text.py) returns the
  documented command, file path, config snippet, and `checked_on` date (`2026-12-31`) for
  `claude-code`, `codex`, `antigravity`, and `cursor`.
  - **Claude Code**: `claude mcp add --transport http research-bridge <url>`, or `.mcp.json`.
  - **Codex**: `codex mcp add research-bridge --url <url>`, or `~/.codex/config.toml`.
  - **Antigravity**: no CLI add command; add `serverUrl` in `.agents/mcp_config.json`.
  - **Cursor**: no CLI add command; add `url` in `.cursor/mcp.json`.
- `GET /api/agents/setup?agent=claude-code|codex|antigravity|cursor` returns
  `{command, file, text, checked_on}`.
- `GET /api/agents/connections/{id}/test` returns whether the connection has ever called the
  server, with `last_seen_at` and a plain message.
- `make connect repo=/path project=KEY` previews changes to `.mcp.json` and `AGENTS.md` and asks
  before writing. `remove=1` removes only the Research Bridge entries and keeps all other text.

## Rules and limits

- The section added to `AGENTS.md` tells the agent to take a task first and stop if none is
  queued. **This is an instruction to the agent, not a technical lock.**
- Broken JSON in `.mcp.json` stops the command with an error and leaves the file untouched.
- Running `make connect` twice makes no duplicate entries.
- The app never starts an agent.

## Checks

Covered by [`tests/test_connect_agent.py`](../../tests/test_connect_agent.py).

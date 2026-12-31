# Connect an agent

Connect Claude Code, Codex, Antigravity, or Cursor to the `/mcp` endpoint with one command or
config snippet, and check whether the agent has called the server.

## How it works

- [`agents/setup_text.py`](../../src/research_bridge_server/agents/setup_text.py) returns the
  documented command, file path, config snippet, and `checked_on` date (`2026-12-31`) for
  `claude-code`, `codex`, `antigravity`, and `cursor`.
  - **Claude Code**: `claude mcp add --transport http research-bridge <url> --header "Authorization: Bearer YOUR_TOKEN"`, or `.mcp.json`.
  - **Codex**: `codex mcp add research-bridge --url <url> --bearer-token-env-var RESEARCH_BRIDGE_TOKEN`, with the token in that variable.
  - **Antigravity**: no CLI add command; add `serverUrl` and `headers` in `.agents/mcp_config.json`.
  - **Cursor**: no CLI add command; add `url` and `headers` in `.cursor/mcp.json`.
- Replace `YOUR_TOKEN` with the token of a new connection. The connection test works only with a
  token, also in personal mode.
- `GET /api/agents/setup?agent=claude-code|codex|antigravity|cursor` returns
  `{command, file, text, checked_on}`.
- `GET /api/agents/connections/{id}/test` returns whether the connection has ever called the
  server, with `last_seen_at` and a plain message.
- `make connect repo=/path project=KEY [url=...]` shows the changes to `.mcp.json` (read by Claude
  Code) and `AGENTS.md` and asks before writing. The token is read from `RESEARCH_BRIDGE_TOKEN`,
  so none is written into the folder. `remove=1` removes only the Research Bridge entries and keeps
  all other text and the line endings.

## Rules and limits

- The section added to `AGENTS.md` tells the agent to take a task first and stop if none is
  queued. **This is an instruction to the agent, not a technical lock.**
- Broken JSON in `.mcp.json` stops the command with an error and leaves the file untouched.
- Running `make connect` twice makes no duplicate entries.
- A damaged section in `AGENTS.md`, such as a start line without an end line, stops the command.
- Checked by hand with Claude Code and Codex. Antigravity and Cursor follow their documentation and
  were not run.
- The app never starts an agent.

## Checks

Covered by [`tests/test_connect_agent.py`](../../tests/test_connect_agent.py).

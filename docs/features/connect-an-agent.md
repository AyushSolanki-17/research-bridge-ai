# Connect an agent

Connect Claude Code, Codex, Antigravity, or Cursor to the `/mcp` endpoint with one command or
config snippet, and check whether the agent has called the server.

## How it works

- [`agent_connections/setup_text.py`](../../src/research_bridge_server/agent_connections/setup_text.py) returns the
  documented command, file path, config snippet, and `checked_on` date (`2026-12-31`) for
  `claude-code`, `codex`, `antigravity`, and `cursor`.
  - **Claude Code**: `claude mcp add --transport http research-bridge <url> --header "Authorization: Bearer YOUR_TOKEN"`, or `.mcp.json`.
  - **Codex**: `codex mcp add research-bridge --url <url> --bearer-token-env-var RESEARCH_BRIDGE_AUTH`, with the token in that variable.
  - **Antigravity**: no CLI add command; add `serverUrl` and `headers` in `~/.gemini/config/mcp_config.json`. It reads no variables, so the token stays out of repositories.
  - **Cursor**: no CLI add command; add `url` and `headers` in `.cursor/mcp.json`, which reads the token from `RESEARCH_BRIDGE_AUTH`.
- Replace `YOUR_TOKEN` with the token of a new connection. The connection test works only with a
  token, also in personal mode.
- `GET /api/agents/setup?agent=claude-code|codex|antigravity|cursor` returns
  `{command, file, text, checked_on}`.
- `GET /api/agents/connections/{id}/test` returns whether the connection has ever called the
  server, with `last_seen_at` and a plain message.
- `make connect repo=/path project=KEY [url=...]` shows its changes and asks before writing. It
  writes `.mcp.json` (Claude Code), `.codex/config.toml` (Codex), `.cursor/mcp.json` (Cursor),
  `.agents/mcp_config.json` (Antigravity) and a section in `AGENTS.md`. `remove=1` removes only the
  Research Bridge entries and keeps all other text and the line endings.
- No token is written into the folder. Claude Code, Codex and Cursor read it from
  `RESEARCH_BRIDGE_AUTH`. The name avoids `_TOKEN`, which some Cursor versions do not pass on.
- Antigravity gets only the address, so its project file works for a server that needs no token.
  With a token, use `~/.gemini/config/mcp_config.json`. Headers you add to the project file stay.
- Codex reads a project file only after you trust the folder, and lists no tools when
  `RESEARCH_BRIDGE_AUTH` is unset, even in personal mode.
- Running `make connect` twice makes no duplicate entries.
- A damaged section in `AGENTS.md`, such as a start line without an end line, stops the command.
- Checked by hand with Claude Code and Codex. Antigravity and Cursor follow their documentation and
  were not run.
- The app never starts an agent.

## Checks

Covered by [`tests/test_connect_agent.py`](../../tests/test_connect_agent.py).

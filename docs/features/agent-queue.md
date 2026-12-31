# Agent queue and MCP tools

Any agent that speaks MCP can take a queued ticket, read only the context it needs, ask a
question, report progress, and send its work to Review. Only a person can mark a ticket Done.

## How it works

- [`agents/models.py`](../../src/research_bridge_server/agents/models.py) defines task states
  (`queued`, `taken`, `asking`, `in_review`, `approved`, `sent_back`, `no_news`), attempt statuses,
  connections, questions, and the 2-hour `no_news` rule.
- [`agents/store.py`](../../src/research_bridge_server/agents/store.py) stores connections, tasks,
  attempts, and questions in PostgreSQL, scoped by `organization_id`, and locks task rows with
  `FOR UPDATE` so simultaneous `take_task` calls have one winner.
- [`agents/service.py`](../../src/research_bridge_server/agents/service.py) holds all queue rules
  shared by the web routes and the MCP tools.
- [`agents/routes.py`](../../src/research_bridge_server/agents/routes.py) exposes:
  - `GET /api/agents/queue`
  - `POST /api/projects/{id}/tasks`
  - `GET /api/tasks/{id}`
  - `POST /api/tasks/{id}/take-back`
  - `POST /api/agent-questions/{id}/answer`
  - `GET /api/agents/connections`, `POST /api/agents/connections`,
    `DELETE /api/agents/connections/{id}`
- [`mcp/server.py`](../../src/research_bridge_server/mcp/server.py) serves MCP over Streamable
  HTTP at `/mcp` using the official `mcp` package (`MCPServer`, `stateless_http=True`). It
  exposes `list_tasks`, `take_task`, `read_task`, `add_progress`, `ask_question`, `report_result`,
  and `give_back_task`.
- [`home/service.py`](../../src/research_bridge_server/home/service.py) shows unanswered agent
  questions under `needs_decision` until a person answers them.

## Rules and limits

- In server mode, `/mcp` requires a Bearer token created via `POST /api/agents/connections` with
  allowed projects and an end date. Cancelled or expired tokens are refused with HTTP 401.
- In personal mode, a Bearer token is optional; when provided, it is validated and scoped to its
  allowed projects just like in server mode.
- `take_task` requires both the agent name and exact model. Two concurrent takes result in one
  winner and one clear refusal.
- `read_task` returns goal, checks, reason, repository, branch, chosen attachments, limits, and
  the latest comment, plus a `left_out` list naming what was omitted.
- A question pauses the task (`asking`) and appears on the home page. The agent receives newly
  answered questions in the `answers` field of its next call.
- `report_result` moves the ticket to `review`. Agents have no tool to mark a ticket Done,
  answer questions, delete records, or change their own permissions.
- A `taken` task with no call for 2 hours is reported as `no_news`. After a person takes it back,
  the old agent receives a refusal on further updates and its reported commits remain recorded.
- Each task receives its own branch slug derived from the ticket title with no ticket number, and
  `read_task` includes a `git worktree add` command for the agent to run itself.
- When two open tasks in the same repository report overlapping `changed_files`, both tasks and
  the person receive a non-blocking warning.
- A whole sprint can be queued via `sprint_id`. Inside a sprint, a needed ticket in `review` is
  enough for a dependent ticket's task to be taken.
- Agent text is stored and returned as plain text data.
- The app never starts an agent or external program.

## Checks

Covered by [`tests/test_agent_queue.py`](../../tests/test_agent_queue.py), including tests through
a real MCP Streamable HTTP client.

# Agent queue and MCP tools

Any agent that speaks MCP can take a queued ticket, read only the context it needs, ask a
question, report progress, and send its work to Review. Only a person can mark a ticket Done.

## How it works

- [`agent_tasks/models.py`](../../src/research_bridge_server/agent_tasks/models.py) defines task states
  (`queued`, `taken`, `asking`, `in_review`, `approved`, `sent_back`, `no_news`), attempt statuses,
  connections, questions, and the 2-hour `no_news` rule.
- `task_repository.py`, `attempt_repository.py`, `question_repository.py` and `activity_repository.py`
  store one kind of row each, scoped by `organization_id`. Taking a task locks its row with
  `FOR UPDATE`, so simultaneous `take_task` calls have one winner.
- [`queue_service.py`](../../src/research_bridge_server/agent_tasks/queue_service.py) holds what a person does with
  the queue and [`work_service.py`](../../src/research_bridge_server/agent_tasks/work_service.py) what an agent does with
  a task. Web routes and MCP tools share them.
- [`agent_connections/`](../../src/research_bridge_server/agent_connections/) holds the connections and their tokens.
- [`agent_tasks/router.py`](../../src/research_bridge_server/agent_tasks/router.py) exposes:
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
- [`work_summary/service.py`](../../src/research_bridge_server/work_summary/service.py) shows unanswered agent
  questions under `needs_decision` until a person answers them.

## Rules and limits

- In server mode, `/mcp` requires a Bearer token created via `POST /api/agents/connections` with
  allowed projects and an end date. Cancelled or expired tokens are refused with HTTP 401.
- In personal mode, a Bearer token is optional; when provided, it is validated and scoped to its
  allowed projects just like in server mode.
- `take_task` requires both the agent name and exact model. Two concurrent takes result in one
  winner and one clear refusal.
- `read_task` returns goal, checks, reason, repository, branch, chosen attachments, limits, the
  latest comment and every answered question, plus a `left_out` list naming what was omitted.
- `take_task` returns an `attempt_id`. `add_progress`, `ask_question`, `report_result`,
  `give_back_task` and the suggest tools need it, so an agent whose task was taken back and given
  to another attempt is refused, also in personal mode without tokens. An agent that lost its
  `attempt_id` gets it back from `read_task` only when it calls with its token.
- A ticket can be queued in To do or In progress. A blocked ticket cannot be taken. A ticket that
  is queued already is left out. For a sprint, each task gets its own branch.
- A branch holds only letters, digits, `.`, `-`, `_` and single slashes, because the agent runs it
  in a Git command. Two unfinished tasks in one repository cannot share it.
- Moving a ticket on the board moves its task: Done approves it, Review back to In progress queues
  it again, and back to To do takes it from the agent.
- Tasks of a part that is turned off, or of a deleted project, are not listed. An archived project
  takes no changes from agents.
- A task with `for_agent` can be taken only by that agent. With a token, the connection's name is
  compared, so an agent cannot claim another name. Without one, the name it gives is compared.
  Case and outer spaces do not matter.
- `PATCH /api/tasks/{id}` with `{"for_agent": ...}` gives a waiting task to another agent, or to any
  with `null`. The web app does not offer this yet.
- A question pauses the task (`asking`) and appears on the home page. The agent receives newly
  answered questions in the `answers` field of its next call.
- `report_result` moves the ticket to `review`. Agents have no tool to mark a ticket Done,
  answer questions, delete records, or change their own permissions.
- A `taken` task with no call for 2 hours is reported as `no_news`. After a person takes it back,
  the old agent receives a refusal on further updates and its reported commits remain recorded.
- Each task receives its own branch slug derived from the ticket title with no ticket number, and
  `read_task` includes a `git worktree add` command for the agent to run itself.
- When two unfinished tasks (taken, asking or in review) in the same repository report
  overlapping `changed_files`, both tasks get a non-blocking warning. Tasks without a named
  repository are compared within their project. The warning stays after one of them is finished.
- A whole sprint can be queued via `sprint_id`. Inside a sprint, a needed ticket in `review` is
  enough for a dependent ticket's task to be taken.
- Agent text is stored and returned as plain text data.
- The app never starts an agent or external program.

## Checks

Covered by [`tests/test_agent_queue.py`](../../tests/test_agent_queue.py), including tests through
a real MCP Streamable HTTP client, and [`tests/test_agent_rules.py`](../../tests/test_agent_rules.py).

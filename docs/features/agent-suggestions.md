# Research tools for agents

Agents working in a research or combined project can read only the research records linked to
their task's ticket, and suggest new questions, decisions, papers, or claims without modifying
any existing record.

## How it works

- [`suggestions/service.py`](../../src/research_bridge_server/suggestions/service.py) saves and decides
  suggestions, for the MCP tools and the web routes. [`research_context.py`](../../src/research_bridge_server/suggestions/research_context.py)
  holds what an agent may read.
- MCP read tools:
  - `get_research_context(task_id)` returns linked questions (without answers or notes),
    decisions, paper metadata (without PDFs or notes), and claims.
  - `get_paper(task_id, paper_id)` returns public metadata for one paper only if it is linked to
    the task's ticket.
- MCP suggest tools save rows in `agent_suggestions` (`state: "pending"`):
  - `suggest_question`, `suggest_decision`, `suggest_paper`, `suggest_claim`.
- Web routes:
  - `GET /api/projects/{id}/suggestions?state=`
  - `POST /api/suggestions/{id}/accept` with optional `{text}`
  - `POST /api/suggestions/{id}/refuse` with `{reason}`
- Pending suggestions appear on the home page and in `GET /api/home/decisions`.

## Rules and limits

- Accepting a suggestion creates a normal record with the person as author and names the agent as
  its source: in a question's scope, in a decision's reason, and in `suggested_by` of a claim or a
  paper. The web app does not show `suggested_by` yet.
- Only the agent that holds the task can suggest, with its `attempt_id`.
- A suggestion can be decided once, also when Accept is pressed many times.
- A suggested paper's DOI is syntax-checked on suggest and looked up in OpenAlex **only** when the
  person accepts it.
- Agents never receive a PDF or its path, private notes, or answers from runs.
- In an engineering-only project these tools refuse with a message that research is turned off.
- Agents have no tool to edit or replace decisions or accept suggestions.

## Checks

Covered by [`tests/test_agent_suggestions.py`](../../tests/test_agent_suggestions.py).

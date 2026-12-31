# Record of agent work

Every agent attempt on a ticket is kept with the agent name, exact model, branch, commits,
checks, problems, what was left out, linked runs, artifacts, and pull requests.

## How it works

- [`agent_tasks/work_service.py`](../../src/research_bridge_server/agent_tasks/work_service.py) validates every
  `report_result` call: it requires a `summary` and either at least one check
  (`{name, result, note}` with `passed`, `failed`, or `not_run`) or a `no_checks_reason`.
- [`agent_tasks/attempt_repository.py`](../../src/research_bridge_server/agent_tasks/attempt_repository.py) saves structured reports
  on `agent_attempts` and records timeline events in `agent_activity`.
- `GET /api/tickets/{id}/work` returns `{attempts: [...]}` with every attempt on the ticket,
  always marked with `source: "reported by the agent"`.
- `GET /api/projects/{id}/agent-activity?after=` returns activity events for a project, optionally
  strictly after an ISO timestamp.
- `add_progress` and `report_result` both accept `runs` (list of run IDs) and merge them onto the
  active attempt. Commits reported during progress stay when the report lists others.
- `read_task` returns `run_environment`. A script that the agent starts with
  `RESEARCH_BRIDGE_TASK` set is listed under the attempt by the run library.

## Rules and limits

- Each text field is capped at 10,000 characters.
- Each attempt holds at most 200 commits, and each list at most 1,000 entries.
- Every attempt is preserved even after a task is given back or taken back.
- HTML or markup in agent text is stored and returned as plain text data.
- Source is always `"reported by the agent"`.

## Checks

Covered by [`tests/test_agent_work.py`](../../tests/test_agent_work.py).

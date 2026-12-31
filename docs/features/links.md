# Links and traces

A person can link research records and tickets inside a project so each record shows what it came from and what came from it, and trace a record across the research chain.

## How it works

The server keeps links in [links/](../src/research_bridge_server/links/).

- [models.py](../src/research_bridge_server/links/models.py) defines `RecordKind`, the single `ALLOWED_PAIRS` list, `allow_pair()`, `TRACE_STEPS`, and link/trace data classes.
- [registry.py](../src/research_bridge_server/links/registry.py) holds the registry where each area registers a resolver returning titles, states, and project IDs.
- [builtin.py](../src/research_bridge_server/links/builtin.py) registers resolvers for `question`, `hypothesis`, `decision`, `paper`, and `ticket`.
- [store.py](../src/research_bridge_server/links/store.py) reads and writes the shared `links` table, scoped to one organization, and provides `has_links()`.
- [service.py](../src/research_bridge_server/links/service.py) checks allowed pairs, same-project membership, engineering-project refusals, bidirectional link grouping, trace BFS, and tickets without a reason.
- [routes.py](../src/research_bridge_server/links/routes.py) exposes:
  - `GET /api/{kind}/{record_id}/links`
  - `POST /api/projects/{project_id}/links`
  - `DELETE /api/links/{link_id}`
  - `GET /api/projects/{project_id}/tickets-without-reason`
  - `GET /api/{kind}/{record_id}/trace`

## Rules and limits

- Every link belongs to one organization and one project. Another organization gets `404`.
- Only pairs in `ALLOWED_PAIRS` may be linked; other pairs return `409`.
- Both ends must belong to the same project; cross-project links return `409`.
- A link is stored once and returned from both sides (`direction: "out"` or `"in"`).
- Research links are refused with `409` on engineering-only projects.
- `tickets-without-reason` returns `[]` when research is turned off on the project. It never blocks work.
- `trace` walks `question`, `paper`, `evidence`, `decision`, `experiment`, `ticket`, `agent_work`, `run`, `claim`, `section`, returning missing steps as `"not recorded"`.
- A record with links cannot be deleted before its links are removed (`409`).

## Checks

Covered by [tests/test_links.py](../tests/test_links.py): allowed pairs from both sides, refused pair, duplicate link, two projects, trace with missing steps, tickets without a reason, deleting a linked paper, engineering-only project, and isolation between organizations.

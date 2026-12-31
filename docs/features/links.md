# Links and traces

A person can link research records and tickets inside a project so each record shows what it came from and what came from it, and trace a record across the research chain.

## How it works

The server keeps links in [links/](../../src/research_bridge_server/links/).

- [models.py](../../src/research_bridge_server/traceability/models.py) defines `RecordKind`, the single `ALLOWED_PAIRS` list, `allow_pair()`, `TRACE_STEPS`, and link/trace data classes.
- [registry.py](../../src/research_bridge_server/traceability/registry.py) holds the registry where each area registers a resolver returning titles, states, and project IDs.
- [fields.py](../../src/research_bridge_server/traceability/fields.py) reads the links that a record's own field makes.
- [builtin.py](../../src/research_bridge_server/traceability/builtin.py) registers resolvers for `question`, `hypothesis`, `decision`, `paper`, `ticket`, `experiment`, `claim`, `section`, and `epic`.
- [repository.py](../../src/research_bridge_server/traceability/repository.py) reads and writes the shared `links` table, scoped to one organization, and provides `has_links()`.
- [service.py](../../src/research_bridge_server/traceability/service.py) checks allowed pairs, same-project membership, engineering-project refusals, bidirectional link grouping, trace BFS, and tickets without a reason.
- [router.py](../../src/research_bridge_server/traceability/router.py) exposes:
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
- A field that names another record counts as a link, without being stored in the links table: the research question of a hypothesis, decision, paper or claim, the hypothesis of an experiment, the paper behind a proof, and the claims in a section. It has `link_id: null` and is removed by changing that field. A stored link between the same two records is shown instead of it.
- A field link does not by itself stop a record from being deleted. Each area has its own rule.
- `trace` follows every link from the record, so other records that share a question also appear. Each item has `extended`: `false` for what led to the traced record or came from it, following the direction of the links, and `true` for what is only joined to it, such as another claim of the same question.
- `agent_work` and `run` have no records yet, so they are always `"not recorded"`.
- Research links are refused with `409` on engineering-only projects.
- `tickets-without-reason` returns `[]` when research is turned off on the project. It never blocks work.
- `trace` walks `question`, `paper`, `evidence`, `decision`, `experiment`, `ticket`, `agent_work`, `run`, `claim`, `section`, returning missing steps as `"not recorded"`.
- A record with links cannot be deleted before its links are removed (`409`).

## Checks

Covered by [tests/test_links.py](../../tests/test_links.py): allowed pairs from both sides, refused pair, duplicate link, two projects, trace with missing steps, tickets without a reason, deleting a linked paper, engineering-only project, and isolation between organizations. [tests/test_record_rules.py](../../tests/test_record_rules.py) covers field links.

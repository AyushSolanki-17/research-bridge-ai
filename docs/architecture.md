# Architecture

One Python package, `src/research_bridge_server/`, holds the paper library and the server. Each record has its own folder directly in it. [registry.py](../src/research_bridge_server/registry.py) lists them all, and [app.py](../src/research_bridge_server/app.py) puts the application together.

```text
request --> core/http (who may enter, size, request ID, errors)
              --> <record>/router.py --> service.py --> repository.py --> PostgreSQL
agent ----> mcp/ --> <record>/tools.py --^
```

| Folder | Holds |
|---|---|
| `core/` | Settings, clock, identity, shared errors, logs and the web border. It knows no record |
| `database/` | Connection, `tables/`, `migrations/`, upgrade and backup. The only place for SQL written by hand |
| `authentication/`, `people/`, `invitations/`, `script_keys/` | Who may enter |
| `projects/`, `tickets/`, `sprints/`, `epics/`, `comments/`, `change_history/` | Planning. Milestones are in `projects/` |
| `questions/`, `hypotheses/`, `decisions/`, `experiments/`, `project_papers/`, `claims/`, `manuscripts/` | Research |
| `traceability/` | Links between records. The one folder that reads the tables of the others, to name and join them |
| `runs/`, `run_ingestion/`, `run_scoring/` | Runs and their results, receiving and importing them, counting answers again |
| `agent_connections/`, `agent_tasks/`, `suggestions/`, `mcp/` | Work with coding agents |
| `work_summary/` | What needs a person today. It has no tables |
| `paper_search/` | OpenAlex and the citation map. Usable as a library |

## Choices

- **One request is one transaction.** A refusal undoes everything.
- **Folders import in one direction.** For the other direction there are events, such as `RunReceived`, and ports, such as `ResultProvider`. `registry.connect_areas` joins them. `tests/test_architecture.py` checks this, the sizes and the layers.
- **Queries are built from the columns in `database/tables/`**, so a value can never become SQL. Lists are read with a fixed number of queries, never one for each record.
- **Bodies are counted while they arrive**, so a request cannot fill the memory. Each kind of address has its own limit in `core/http/request_rules.py`.
- **Limits that protect the server are not named in answers.** The log says why a request was refused.

## Errors

Every error is `application/problem+json` (RFC 9457):

```json
{
  "type": "about:blank",
  "title": "Not Found",
  "status": 404,
  "detail": "There is no such ticket. It may be in another organization.",
  "code": "ticket_not_found",
  "request_id": "9f2c..."
}
```

`detail` is for people. Programs decide by `code`, which is the name of the error class. Wrong input adds `errors`, a list of `{field, message}`. The statuses are in [personal mode](features/personal-mode.md#errors-and-logs).

## Paper search

`openalex_client.py` holds everything about OpenAlex. `citation_map.py` follows citations for up to three steps and says why it stopped. `cache.py` keeps answers for 7 days in one file.

- **One shared HTTP client** for the life of the server, so connections are reused.
- **References are fetched 100 at a time**, with the batches running together.
- **Lists ask for fewer fields** than the paper page. Abstracts and reference lists made one list about 1.2 MB.
- **The library needs only `httpx`.** No web framework and no database. A test checks it.

| Route | Returns |
|---|---|
| `GET /api/search?q=` | `{total, papers}` |
| `GET /api/papers/{id}` | One paper with its abstract and reference IDs |
| `GET /api/papers/{id}/references` | `{total, papers}`, papers it cites |
| `GET /api/papers/{id}/citations?page=` | `{total, papers}`, papers that cite it, 50 per page |
| `GET /api/papers/{id}/map?direction=&steps=&limit=` | Papers and links up to 3 steps away. See [citation map](features/citation-map.md) |

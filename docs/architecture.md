# Architecture

```text
web request --> api.py --> citation_map.py --> openalex.py --> OpenAlex
                  |                                 ^  |
                  `---- search, papers, lists ------'  `--> cache.py (one SQLite file)
```

| File | Job |
|---|---|
| `src/research_bridge_server/paper_search/openalex_client.py` | Builds OpenAlex requests, turns answers into papers, handles errors |
| `src/research_bridge_server/paper_search/citation_map.py` | Follows citations for one to three steps and says why it stopped |
| `src/research_bridge_server/paper_search/cache.py` | Saves answers for 7 days |
| `src/research_bridge_server/paper_search/router.py` | Web routes and settings. Can also serve the built web app |

## Choices

- **One shared HTTP client** for the life of the server, so connections are reused.
- **References are fetched 100 at a time**, with the batches running together.
- **Lists ask for fewer fields** than the paper page. Abstracts and reference lists made one list about 1.2 MB.
- **SQLite for saved answers**, so running the server needs no database. Another store works if it has the same async `get(key)` and `put(key, data)` methods.
- **FastAPI is optional.** The library needs only `httpx`.

## Web API

| Route | Returns |
|---|---|
| `GET /api/search?q=` | `{total, papers}` |
| `GET /api/papers/{id}` | One paper with its abstract and reference IDs |
| `GET /api/papers/{id}/references` | `{total, papers}`, papers it cites |
| `GET /api/papers/{id}/citations?page=` | `{total, papers}`, papers that cite it, 50 per page |
| `GET /api/papers/{id}/map?direction=&steps=&limit=` | Papers and links up to 3 steps away. See [citation map](features/citation-map.md) |

Errors return `{detail}` with a plain message: 404 for an unknown paper, 422 for bad input, 429 when OpenAlex limits requests and 502 when it fails. For 422, `detail` is FastAPI's list of problems.

## Workspace server

```text
web app --> workspace/api.py --> paper routes (api.py)
                  |
                  +--> accounts (who is asking) --> PostgreSQL
                  `--> projects, tickets, sprints, home --> PostgreSQL
```

`src/research_bridge_server/` is a second server, installed with the `workspace` extra. It adds projects, tickets and sprints to the paper routes. `accounts/` says who makes each request: the one local person, or in [server mode](features/server-mode.md) the person signed in. Each area has `routes.py` and `service.py`. An area calls another area's functions, never its tables. One request is one database transaction. The library never imports this folder. The research areas (`research`, `library`, `experiments`, `claims`, `manuscripts`) and `epics` follow the same shape. `links` is the one area that reads the tables of all the others, to name and join records.

The agent queue adds `agents/` (connections, queued tasks, attempts, work records, activity, questions, review decisions, and setup text), `suggestions/` (pending research suggestions proposed by agents), and `mcp/` (Streamable HTTP MCP server at `/mcp` built with the official `mcp` package). All MCP tools call the same services as the web routes. See [the workspace](features/personal-mode.md), [agent queue](features/agent-queue.md), and [decision 1](decisions/0001-database-changes.md).

# Run the workspace on your own computer

One person plans projects, tickets and sprints on their own computer, without sign-in.

| You want to | Do this |
|---|---|
| Start the API: search, projects, tickets | `make start`. It restarts after each change. It needs Docker |
| Use it in a browser | Start [the web app](https://github.com/AyushSolanki-17/research-bridge-ui) and open http://localhost:3000 |
| Only search papers, with no database | `make dev` |
| Stop it | Ctrl+C |

[Backups](database.md#backups) are in the database file.

## How it works

1. `make start` runs `make db` and starts [`__main__.py`](../../src/research_bridge_server/__main__.py).
2. [`config.py`](../../src/research_bridge_server/core/config.py) reads the environment and refuses to start in the wrong place.
3. [`app.py`](../../src/research_bridge_server/app.py) puts the application together, with the paper routes of [`router.py`](../../src/research_bridge_server/paper_search/router.py).
4. Every request passes [`middleware.py`](../../src/research_bridge_server/core/http/middleware.py). It gives an ID, refuses strangers, answers unexpected errors and logs one line.
5. A route gets the person from [`accounts`](../../src/research_bridge_server/core/identity.py) and passes it to a service. In personal mode it is always the same person and organization.

| Setting | Meaning |
|---|---|
| `APP_MODE` | `personal` here, set by `make start`. For passwords and other computers see [server mode](server-mode.md) |
| `DATABASE_URL` | The database. The Makefile names the local one |
| `WEB_DIR` | Optional folder with a built static web app, served at every address that is not `/api` |
| `OPENALEX_API_KEY`, `CACHE_FILE` | As for [paper search](search.md) |

## Errors and logs

Every error has the same form, with a sentence in `detail`, a fixed `code` for programs and a `request_id`. See [errors](../architecture.md#errors). The ID is also in the `X-Request-ID` header and on every log line of that request.

| Status | Meaning |
|---|---|
| 403 | Another computer, another host name, or a change from another website |
| 404 | There is no such record or address |
| 409 | A rule does not allow it now, or the record changed meanwhile |
| 422 | Wrong input. The answer names the field, not the value |
| 500 | A mistake in the code. The log has the place |
| 503 | The database does not answer |

## Rules and limits

- It refuses to start without `APP_MODE`, and in personal mode and when Cloud Run's `K_SERVICE` is set.
- It listens on 127.0.0.1 only, and refuses other computers and other host names.
- A change must come from the app's own address. A program that sends no `Origin`, such as `curl`, is accepted.
- Every program on this computer can use it. There is no password.
- Logs never hold the query, the body or the message of an unexpected error.
- The port is 8000, the same as `make dev`, so only one of them runs at a time.

## Checks

`tests/test_settings.py` covers refusing to start. `tests/test_server.py` covers each refusal, each error type, request IDs and logs.

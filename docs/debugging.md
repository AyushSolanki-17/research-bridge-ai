# Debugging

Start here when something is wrong. The [debug-problem skill](../.agents/skills/debug-problem/SKILL.md) has the full method.

## First five minutes

1. Read the whole error. Find the first line that is in `src/`.
2. Run the checks in [AGENTS.md](../AGENTS.md#checks). Do they already fail?
3. Run `git log --oneline -10`. What changed last?
4. Repeat the problem with the smallest request you can.

## Useful commands

| To | Run |
|---|---|
| Start the server and see every request | `uv run uvicorn research_bridge_server.paper_search.router:app --reload` |
| Try a route by hand | Open http://localhost:8000/docs while the server runs |
| Run one test and stop in the debugger when it fails | `uv run pytest tests/test_openalex.py -k name --pdb` |
| Find the commit that broke it | `git bisect start`, then mark commits `good` or `bad` |

## Where to look

A paper request goes through `paper_search/router.py`, then `openalex_client.py`, then `cache.py`. The citation map adds `citation_map.py` before `openalex_client.py`.

## Known problems

| You see | Cause | Do |
|---|---|---|
| Error 429, "OpenAlex is limiting requests" | Too many requests without an API key | Wait, or set `OPENALEX_API_KEY` |
| Error 502, "OpenAlex did not answer" | The network or OpenAlex is down. We already tried twice | Check https://api.openalex.org/works/W2741809807 in a browser |
| Error 502, "OpenAlex sent an unreadable answer" | Something else answered, such as the sign-in page of a public network | Open https://api.openalex.org/works/W2741809807 in a browser |
| Old details about a paper | Answers are saved for 7 days | Stop the server, delete the cache file (`CACHE_FILE`, or `cache.db`), and start again |
| `total` is larger than the number of references shown | OpenAlex does not return every ID it lists | Nothing. The page explains it |

## Not there yet

The server writes no log lines of its own, and errors have no request ID.

## Workspace and database

| You see | Cause | Do |
|---|---|---|
| `APP_MODE must be 'personal' or 'server'` | The server was started directly | Use `make start`, or see [server mode](features/server-mode.md) |
| 401 for every request | Server mode, and no one is signed in | Sign in, or use `make start` |
| 429 at sign-in or password change | Seven wrong passwords in 15 minutes | Wait |
| `address already in use` | Another server runs on port 8000 | Find it with `lsof -nP -iTCP:8000` |
| 403 for every request | The address is not `localhost` or `127.0.0.1` | Open the app at one of those |
| `Cannot connect to the Docker daemon` | Docker is not running | Start Docker |
| `port is already allocated` | Another program uses port 5433 | Find it with `lsof -nP -iTCP:5433` |
| `Cannot connect to database ...` | The database is stopped, or `DATABASE_URL` is wrong | `make db-server` |
| `a migration failed` | The last `Running upgrade` line names it. Nothing was changed | Fix that file, then `make db` |
| `Can't locate revision` | The database was upgraded by other code | Get that code, or [rebuild it](features/database.md#rebuild-before-the-first-release) |
| `Multiple head revisions` | Two branches added a migration after the same one | Point your `down_revision` at the newest migration on `main` |
| Every request hangs, also `/api/health` | An `async` route waited for a database lock on the event loop | Restart. Lock in a thread, and never hold a lock across a slow `await` |
| `Refusing to upgrade the main database from a Git worktree` | `make start` or `make db` was run inside a worktree | Use `make try` (isolated database and port 8100+) and `make try-clean` when done |
| Every request hangs after several Accept clicks | An `async` route waited for a row lock on the event loop | Keep routes that lock rows as plain `def` |
| An agent gets 403 "Script keys can only send runs" | A new path takes Bearer tokens but the request gate does not know it | Add it to `_AGENT_PATHS` in `requests.py` |

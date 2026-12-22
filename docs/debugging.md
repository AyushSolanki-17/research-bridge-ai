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
| Start the server and see every request | `uv run uvicorn research_bridge.api:app --reload` |
| Try a route by hand | Open http://localhost:8000/docs while the server runs |
| Run one test and stop in the debugger when it fails | `uv run pytest tests/test_openalex.py -k name --pdb` |
| Find the commit that broke it | `git bisect start`, then mark commits `good` or `bad` |

## Where to look

A request goes through `api.py`, then `openalex.py`, then `cache.py`. The citation map adds `citation_map.py` before `openalex.py`.

## Known problems

| You see | Cause | Do |
|---|---|---|
| Error 429, "OpenAlex is limiting requests" | Too many requests without an API key | Wait, or set `OPENALEX_API_KEY` |
| Error 502, "OpenAlex did not answer" | The network or OpenAlex is down. We already tried twice | Check https://api.openalex.org/works/W2741809807 in a browser |
| Old details about a paper | Answers are saved for 7 days | Stop the server, delete the cache file (`CACHE_FILE`, or `cache.db`), and start again |
| `total` is larger than the number of references shown | OpenAlex does not return every ID it lists | Nothing. The page explains it |

## Not there yet

The server writes no log lines of its own, and errors have no request ID.

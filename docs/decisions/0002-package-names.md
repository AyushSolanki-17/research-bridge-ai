# Decision 2: Separate package names for the server and the library

## What

- The server package is `research-bridge-server`, imported as `research_bridge_server`.
- The lightweight client library lives in `library/` as package `research-bridge`, imported as `research_bridge`, licensed under Apache-2.0 with no dependencies.
- Both packages can be installed in the same Python environment without colliding.
- Server areas sit directly under `src/research_bridge_server/`: `accounts/`, `projects/`, `tickets/`, `home/`, `database/`, and `papers/`.

## Why

People who only want to call Research Bridge from their own scripts should be able to run `import research_bridge` without installing the server, PostgreSQL, or FastAPI. Giving the server its own import name keeps the two packages cleanly separated and allows the library to carry its own Apache-2.0 license while the server stays under PolyForm Shield 1.0.0.

`papers/` keeps its core modules (`openalex.py`, `cache.py`, `citation_map.py`) free of PostgreSQL and FastAPI imports so the paper lookup code remains usable on its own.

## Status

Accepted. These package and import names are final after the first release.

# Research Bridge AI

**Find academic papers and follow their citations.** A small, typed Python library with an optional web server, built on [OpenAlex](https://openalex.org).

[![Check](https://github.com/AyushSolanki-17/research-bridge-ai/actions/workflows/check.yml/badge.svg)](https://github.com/AyushSolanki-17/research-bridge-ai/actions/workflows/check.yml)
![Python 3.13+](https://img.shields.io/badge/python-3.13%2B-3776AB?logo=python&logoColor=white)
![Typed with mypy strict](https://img.shields.io/badge/mypy-strict-2A6DB2)

Looking for the web app? See [Research Bridge UI](https://github.com/AyushSolanki-17/research-bridge-ui).

## What it does

- **Search** by title or topic, or open one paper by DOI or OpenAlex ID.
- **Read the details:** authors, venue, abstract, links, citation count and retraction mark.
- **Follow citations** both ways: the papers it cites and the papers that cite it.
- **Map citations** for one to three steps, with the reason when the map is incomplete.
- **Save answers** for 7 days in one SQLite file, so repeat visits are fast and free.
- **Stay honest about gaps.** A missing value is `None`, not zero, and an incomplete list says so.

## Quick start

Install [uv](https://docs.astral.sh/uv/), then:

```sh
git clone https://github.com/AyushSolanki-17/research-bridge-ai.git
cd research-bridge-ai
cp .env.example .env
git config core.hooksPath .githooks   # checks commit messages
uv sync --all-extras
uv run uvicorn research_bridge_server.paper_search.router:app --env-file .env --reload
```

Open http://localhost:8000/docs to try the API.

OpenAlex works without a key, but its daily allowance is small and it sometimes refuses searches without one. A [free key](https://openalex.org/settings/api) helps; put it in `.env`.

## Web API

| Route | Returns |
|---|---|
| `GET /api/search?q=` | The best 20 matches and the total number of matches |
| `GET /api/papers/{id}` | One paper with its abstract and reference IDs |
| `GET /api/papers/{id}/references` | The papers it cites |
| `GET /api/papers/{id}/citations?page=` | The papers that cite it, 50 per page |
| `GET /api/papers/{id}/map?direction=&steps=&limit=` | The papers and links up to 3 steps away |

The web app runs on its own server and passes `/api` requests here. To serve a static web build from this server instead, set `WEB_DIR` to its folder.

## Use as a library

The library needs only `httpx`. Add it to your project:

```sh
uv add git+https://github.com/AyushSolanki-17/research-bridge-ai.git
```

```python
import asyncio

import httpx
from research_bridge_server.paper_search.cache import FileCache
from research_bridge_server.paper_search.openalex_client import OpenAlex


async def main():
    async with httpx.AsyncClient(base_url="https://api.openalex.org", timeout=15) as client:
        papers = OpenAlex(client, FileCache("cache.db"))
        print(await papers.references("W2741809807"))


asyncio.run(main())
```

## How it fits together

```mermaid
flowchart LR
    web[Web request] --> api[router.py] --> openalex[openalex_client.py] --> OA[(OpenAlex)]
    code[Your Python code] --> openalex
    openalex --> cache[(cache.py<br/>one file)]
```

## Develop

```sh
make          # list the short commands
make check    # lint, format, types and tests
```

## Learn more

[How it works](docs/README.md) · [Architecture](docs/architecture.md) · [Plan](docs/plan.md) · [Instructions for coding agents](AGENTS.md)

## Workspace

`make start` also serves projects, tickets and sprints, kept in a local PostgreSQL database. It is for one person on their own computer and has no sign-in. See [the workspace](docs/features/personal-mode.md).

## License

[PolyForm Shield 1.0.0](LICENSE). You may use, change and self-host it, including at work, but not to provide a product that competes with it. It is source available. Versions published earlier under Apache-2.0 stay under Apache-2.0.

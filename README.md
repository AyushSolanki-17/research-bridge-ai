# Research Bridge AI

Find papers and follow their citations, using data from [OpenAlex](https://openalex.org). Use it as a Python library or as a web server.

## Run

Install [uv](https://docs.astral.sh/uv/), then:

```sh
cp .env.example .env
git config core.hooksPath .githooks   # checks commit messages
uv sync --all-extras
uv run uvicorn research_bridge.api:app --env-file .env --reload
```

Open http://localhost:8000/docs to try the API. OpenAlex works without a key, but its daily allowance is small and it sometimes refuses searches without one. A [free key](https://openalex.org/settings/api) helps; put it in `.env`.

To serve the web app from the same server, set `WEB_DIR` to its built `dist` folder.

## Use as a library

```python
import asyncio

import httpx
from research_bridge import FileCache, OpenAlex


async def main():
    async with httpx.AsyncClient(base_url="https://api.openalex.org", timeout=15) as client:
        papers = OpenAlex(client, FileCache("cache.db"))
        print(await papers.references("W2741809807"))


asyncio.run(main())
```

Run `make` to list the short commands, such as `make setup`, `make dev` and `make check`.

## Learn more

[How it works](docs/README.md) · [Plan](docs/plan.md) · [Instructions for coding agents](AGENTS.md)

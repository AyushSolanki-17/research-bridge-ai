# Search

Find papers by title or topic. Entering a DOI or OpenAlex ID opens that exact paper.

## How it works

1. `OpenAlex.search` in [openalex_client.py](../../src/research_bridge_server/paper_search/openalex_client.py) checks whether the text is a DOI or OpenAlex ID. If so, it loads that one paper.
2. Otherwise it sends the text to OpenAlex and returns the best 20 matches, with the total number of matches.

DOIs work as `10.…`, `doi:10.…` or a full link.

## Route and answer

`GET /api/search?q=` returns `{total, papers}`. Each paper has `id`, `title`, `year`, `authors`, `venue`, `cited_by_count`, `retracted`, `doi`, `source` (`OpenAlex`), `record_id` (the OpenAlex ID), `source_url` and `fetched_at` (ISO 8601 UTC time when the record was fetched, preserved from cache).

## Rules and limits

- OpenAlex searches titles, abstracts and some full text, so totals can be very large.
- `|`, `?`, `*`, `~` and `"` are removed first, because OpenAlex rejects them or reads them as commands.
- Only the first 20 matches are available.
- Without an API key, OpenAlex sometimes refuses searches when it is busy. The message says to try again or add a key.

## Checks

`tests/test_openalex.py` covers DOIs, symbols, saved results and errors.

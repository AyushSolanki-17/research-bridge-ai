# Paper details

Show one paper: title, year, authors, venue, abstract, citation count, retraction mark, links and the IDs of the papers it cites.

## How it works

`OpenAlex.paper` in [openalex_client.py](../../src/research_bridge_server/paper_search/openalex_client.py) loads the record by OpenAlex ID or DOI. `to_paper` keeps the fields we use, and `abstract` rebuilds the text from the word positions OpenAlex provides.

## Rules and limits

- A missing value stays `None`. A citation count of `0` means OpenAlex reported zero.
- `retracted` repeats what OpenAlex says. No mark does not prove a paper is sound.
- `source` is always `OpenAlex` and `record_id` is the OpenAlex ID of the record (`id`).
- `fetched_at` is the ISO 8601 UTC time when we loaded the record, which can be up to 7 days ago.

## Checks

`tests/test_openalex.py` covers missing values, abstract order, unknown papers and retries.

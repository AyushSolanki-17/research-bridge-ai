# References and citations

List the papers a paper cites, and the papers that cite it. Both show the most cited first.

## How it works

- **References:** `OpenAlex.references` in [openalex_client.py](../../src/research_bridge_server/paper_search/openalex_client.py) takes the paper's reference IDs and fetches them 100 at a time. The batches run together.
- **Citations:** `OpenAlex.citations` asks OpenAlex for papers citing this one, 50 per page.

## Rules and limits

- Every paper in both lists carries `source` (`OpenAlex`), `record_id` (its OpenAlex ID) and `fetched_at` (ISO 8601 UTC time when it was fetched, preserved from cache).
- OpenAlex does not return some of the papers it lists. `total` counts all of them, so the difference shows how many are missing.
- An empty list can mean that the OpenAlex record is incomplete.
- Citations stop at page 200, because OpenAlex stops at 10,000 results.
- The first load of a long list took 2 to 4 seconds on 22 December 2026. Most of that is OpenAlex sending author affiliations, which it cannot leave out. A saved list takes about 10 ms.

## Checks

`tests/test_openalex.py` covers batches, order, missing papers and saved results. To try a long list by hand, open `W2020332193`, which has 319 references.

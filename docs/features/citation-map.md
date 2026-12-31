# Citation map

Follow citations for one to three steps from a starting paper, and get the papers and the links between them.

## How it works

1. `citation_map` in [citation_map.py](../../src/research_bridge_server/paper_search/citation_map.py) loads the starting paper.
2. For each step it asks `OpenAlex.linked` in [openalex_client.py](../../src/research_bridge_server/paper_search/openalex_client.py) for the neighbours of all papers found in the step before, 100 papers per request. Requests of one step run together.
3. New papers are added, most cited first, until the limit is reached.
4. Links are read from the reference lists of the papers on the map. A paper met again in a later step keeps the record it was first shown with, so its links have the same `fetched_at` as the paper.

## Request

`GET /api/papers/{id}/map`. `{id}` is an OpenAlex ID, such as `W2741809807`: `W` and up to 19 digits.

| Input | Values | Default |
|---|---|---|
| `direction` | `cites` (papers it cites), `cited_by` (papers that cite it) or `both` | `both` |
| `steps` | 1 to 3 | 1 |
| `limit` | 2 to 200 papers, counting the starting paper | 100 |

With `both`, every step goes both ways. A two-step map can therefore hold another paper that cites the same reference.

## Answer

| Field | Meaning |
|---|---|
| `start_id` | ID of the starting paper. It can differ from the ID asked for, if OpenAlex merged two records |
| `direction`, `steps`, `limit` | What was asked for |
| `complete` | `true` only if nothing is known to be missing |
| `stopped_by` | `limit`, `error` or `null` if all steps were finished |
| `message` | A sentence to show when `complete` is `false`, otherwise `null` |
| `unavailable_references` | References that OpenAlex lists but does not return. `null` if the map stopped early, because it is not known then |
| `papers` | The starting paper, then the others by step, most cited first in each step |
| `links` | Every citation between two papers in `papers` |

Each paper has the same fields as in [search](search.md) results (`id`, `title`, `year`, `authors`, `venue`, `cited_by_count`, `retracted`, `doi`, `source`, `record_id`, `source_url`, `fetched_at`) and `step`: 0 for the starting paper, otherwise the fewest steps in which it was found. Everything except `id`, `authors`, `source`, `record_id`, `source_url`, `fetched_at` and `step` can be `null`.

Each link has:

| Field | Meaning |
|---|---|
| `citing_id` | ID of the paper that cites the other |
| `cited_id` | ID of the paper being cited |
| `source` | Where the link came from, always `OpenAlex` |
| `record_id` | ID of the OpenAlex record that reported the link (the citing paper's ID) |
| `fetched_at` | ISO 8601 UTC time when that citing paper's record was fetched. Preserved when served from cache |

| `complete` | `stopped_by` | `message` |
|---|---|---|
| `true` | `null` | `null` |
| `false` | `null` | "OpenAlex lists 3 more references but does not return them." |
| `false` | `limit` | "Stopped in step 2 at the limit of 200 papers." |
| `false` | `error` | "Step 2 is incomplete." and then what went wrong |

## Errors

| Status | When |
|---|---|
| 404 | OpenAlex does not have the starting paper |
| 422 | An input is outside the values above. `detail` is a list of problems |
| 429 | OpenAlex limits requests before the starting paper is loaded |
| 502 | OpenAlex fails or sends an unreadable answer before the starting paper is loaded |

Except for 422, `detail` is a sentence to show. A failure after the starting paper is loaded returns 200 with `stopped_by: "error"` and the papers found so far. Finished requests are saved, so trying again continues from there.

## Rules and limits

- A link means that one paper refers to another. It does not mean support or agreement.
- Links also join papers of the same step, so there can be more links than papers.
- A paper with an unknown citation count is ranked after the others.
- With `both`, the most cited papers win, whichever way they were found. One direction can fill the whole limit.
- A map stops in the first step that does not fit, so well-known papers often reach the limit in step 1 or 2.
- The same input and saved answers give the same map.
- The whole map is returned in one answer. On 22 December 2026 a first map of 40 papers took 3 seconds and one of 200 papers 5 to 10 seconds. A saved map of 200 papers took 0.2 seconds.
- As a library, `citation_map` raises `ValueError` for steps or a limit outside the values above.

## Checks

`tests/test_citation_map.py` covers directions, steps, links, batches, limits, failures, missing references and loops. To try it by hand, open `/api/papers/W2741809807/map?direction=cites` on a running server.

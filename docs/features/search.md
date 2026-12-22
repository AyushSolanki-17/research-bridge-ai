# Search

Find papers by title or topic. Entering a DOI or OpenAlex ID opens that exact paper.

## How it works

1. `OpenAlex.search` in [openalex.py](../../src/research_bridge/openalex.py) checks whether the text is a DOI or OpenAlex ID. If so, it loads that one paper.
2. Otherwise it sends the text to OpenAlex and returns the best 20 matches, with the total number of matches.

DOIs work as `10.…`, `doi:10.…` or a full link.

## Rules and limits

- OpenAlex searches titles, abstracts and some full text, so totals can be very large.
- `|`, `?`, `*`, `~` and `"` are removed first, because OpenAlex rejects them or reads them as commands.
- Only the first 20 matches are available.
- Without an API key, OpenAlex sometimes refuses searches when it is busy. The message says to try again or add a key.

## Checks

`tests/test_openalex.py` covers DOIs, symbols, saved results and errors.

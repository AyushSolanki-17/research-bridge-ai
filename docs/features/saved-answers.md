# Saved answers

Answers from OpenAlex are saved for 7 days. Repeat visits are fast and use none of the daily allowance.

## How it works

`FileCache` in [cache.py](../../src/research_bridge/cache.py) stores each answer as JSON in one SQLite file, set by `CACHE_FILE`. Keys look like `paper:W1`, `references:W1`, `citations:W1:2`, `linked:cites:W1|W2:1` and `search:graph networks`.

Saved answers keep the original `source`, `record_id` and `fetched_at` recorded when OpenAlex was called. If upgrading from an older cache file whose entries do not have those fields, delete `CACHE_FILE` or wait for entries to expire after 7 days.

## Rules and limits

- Only public OpenAlex data and search text are stored. The file therefore shows what was searched.
- Old entries are ignored after 7 days and replaced when asked for again. They are not deleted, so the file grows. Deleting the file is safe.
- Errors are never saved.
- Changing the shape of a paper requires deleting the file or changing the keys.

## Checks

`tests/test_cache.py` covers restarts and expiry.

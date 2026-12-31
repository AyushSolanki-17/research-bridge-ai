# Run records

A person or script can record runs with their commit, settings, seed, results, files, and events, compare runs side by side, and link them to tickets, experiments, and claims.

## How it works

The server keeps runs in [runs/](../../src/research_bridge_server/runs/).

- [models.py](../../src/research_bridge_server/runs/models.py) defines `Run`, `RunState`, `NumberSource`, `RunWarning`, `RunResultRecord`, `ResultVersion`, `ResultRange`, `RunFile`, `RunEvent`, `SeriesPoint`, `RunComparison`, `effective_state`, `compute_warnings`, `wilson_interval_95`, `downsample_series`, and `compute_comparison`.
- [repository.py](../../src/research_bridge_server/runs/repository.py), `result_repository.py`, `event_repository.py` and `file_repository.py` read and write one kind of row each, scoped to one organization.
- [provider.py](../../src/research_bridge_server/runs/provider.py) provides `DatabaseResultProvider` so claims read each result's current value, source, commit status, run count, and attached file status.
- [service.py](../../src/research_bridge_server/runs/service.py) validates parent links, computes warnings and ranges, keeps result history intact, and excludes `not_valid` runs from comparison averages.
- [router.py](../../src/research_bridge_server/runs/router.py) exposes:
  - `GET /api/projects/{project_id}/runs?experiment=&ticket=&state=`
  - `POST /api/projects/{project_id}/runs`
  - `GET /api/projects/{project_id}/runs/compare?ids=`
  - `GET /api/runs/{run_id}`
  - `GET /api/runs/{run_id}/events?after=&kind=`
  - `GET /api/runs/{run_id}/series?name=`
  - `POST /api/runs/{run_id}/correct`
  - `POST /api/runs/{run_id}/invalidate`
  - `GET /api/runs/{run_id}/answers?only=repeated|wrong|missing`
  - `DELETE /api/runs/{run_id}/answers`
  - `POST /api/projects/{project_id}/runs/import?preview=true`
- [run_ingestion/](../../src/research_bridge_server/run_ingestion/) receives and imports runs. `service.py` saves events in groups and repeats nothing, `import_service.py` imports `.rbrun`, `.jsonl` and `.csv` files, and `archive.py` reads `.rbrun` files in memory and rejects unsafe paths, unknown entries and more than 200 MB unpacked. A table row with any bad value is reported and not saved.
- [run_scoring/](../../src/research_bridge_server/run_scoring/) stores prediction answers privately in `run_answer`, keeps the last answer for each document, counts the supported metrics again (`accuracy`, `macro_f1`, `exact_match`, `mae`), and saves a `counted_again` version when the score differs beyond rounding.

## Rules and limits

- Every run belongs to one organization and one project. Another organization gets `404`.
- A run requires a `ticket`, an `experiment`, or both. Runs work in engineering-only projects when linked to a ticket.
- Every number carries its `source`: `counted_again`, `sent_by_script`, `reported_by_agent`, or `typed_by_person`.
- Events are unique on `(run_id, number)`. Repeated events are ignored and late events never move `last_signal_at` backwards.
- Stored states are `running`, `finished`, `failed`, and `not_valid`. A `running` run whose last signal is more than 10 minutes old is shown as `no_news`; the server never guesses `failed`.
- A result is never overwritten. Corrections append a new version with a reason and flag claims using that result as `result_changed`.
- `warnings` reports `no_commit`, `code_not_committed`, `no_seed`, `only_one_run`, and `no_news`.
- `series` returns at most 1,000 points per metric name and always preserves the first, last, lowest, and highest points.
- `compare` returns runs as rows, results as columns, differing settings, averages over valid runs only, and excluded `not_valid` runs with their reasons.
- `range` returns min/max across multiple valid runs, or the 95% Wilson score interval when a single run provides `correct_count` and `total_count`.
- `started_at`, `ended_at` and event times are the script's own, never later than the server's time. `last_signal_at` is the server's time.
- A large set of answers arrives in parts and is counted when the last part is here. Another result of the same run, such as `loss`, does not replace the recount of a score.
- A `.csv` or `.jsonl` row that equals an earlier import is not added again. Equal rows inside one file are separate runs.
- The run library reads commit and uncommitted changes directly from `.git` without running `git`: working-tree edits/deletions (index v2, v3, v4), staged edits/adds/deletions (loose and packed objects, idx v2 with ofs/ref deltas), untracked files (respecting `.gitignore`, `.git/info/exclude`, and `core.excludesFile`), changed file permissions, linked worktrees, and submodules. Repositories in git's SHA-256 format are not read and always count as having uncommitted changes. If the index or `HEAD` tree cannot be read, it reports `has_uncommitted_changes: true` rather than claiming clean.
- Files store metadata only (`name`, `size`, `sha256`, `place`).

## Checks

Covered by [tests/test_runs.py](../../tests/test_runs.py): creating runs with and without experiments, engineering projects, repeated and late events, 100,000-point series downsampling, corrections flagging claims, `no_news` after 10 minutes, Wilson interval and min/max ranges, comparison excluding `not_valid` runs, links, and isolation between organizations.

# research-bridge

Lightweight, zero-dependency Python library for recording experiment and engineering runs to Research Bridge. Requires Python 3.9 or newer.

## Quick start

```python
import research_bridge as rb

with rb.start("LDM-13", config={"lr": 0.001, "batch": 32}, seed=42) as run:
    for step in range(100):
        run.log({"loss": 1.0 / (step + 1)}, step=step)
    run.result("accuracy", 0.85, unit="share", correct_count=85, total_count=100)
    run.file("metrics.json")
    run.predictions(ids, predicted, expected, only_right_or_wrong=True)
```

## Connection order

Address and script key are resolved in this order:

1. Arguments passed to `rb.start(..., url=..., key=...)`
2. Environment variables `RESEARCH_BRIDGE_URL` and `RESEARCH_BRIDGE_KEY`
3. `~/.research-bridge/config.json` with `{"url": "...", "key": "..."}`

Without an address, runs are written safely to `~/.research-bridge/runs/<run>/` only.

## How it stays out of the way

- `run.log(...)` appends one line to a local file and returns immediately. A single background thread sends batches over OTLP/HTTP JSON (`POST /api/otlp/v1/logs`).
- Repeated sends are safe because `(run_id, number)` is unique.
- Errors inside `with` mark the run as `failed` and are re-raised unchanged.
- On HTTP 401 or 403, sending stops with a warning and the local file is kept.
- Forked worker processes and non-zero distributed ranks (`RANK` / `LOCAL_RANK`) send nothing.
- Git commit is read directly from `.git` without spawning any program. Environment variables, command line arguments, source code, and raw data are never recorded.
- Fully sent run folders are removed after 14 days.

## Command line

```sh
python -m research_bridge send
python -m research_bridge pack <run-id> -o run.rbrun
```

## License

[Apache-2.0](LICENSE)

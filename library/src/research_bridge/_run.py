"""The Run context manager and start() entry point."""

from __future__ import annotations

import hashlib
import json
import math
import os
import threading
import time
import uuid
import warnings
from collections.abc import Sequence
from decimal import Decimal
from pathlib import Path
from typing import Any, Literal, TextIO

from research_bridge._config import resolve_base_dir, resolve_connection
from research_bridge._git import read_computer_name, read_environment, read_git_info
from research_bridge._sender import EVENTS_FILE, BackgroundSender, Transport, cleanup_old_sent_runs

_warned_no_address = False
_warned_predictions = False
_INT32_MIN = -2_147_483_648
_INT32_MAX = 2_147_483_647
_PREDICTION_CHUNK_SIZE = 500


def _is_primary_rank() -> bool:
    """In multi-GPU distributed jobs, only rank 0 records."""
    for var in ("RANK", "LOCAL_RANK"):
        value = os.environ.get(var)
        if value is not None and value.strip() not in ("", "0"):
            return False
    return True


def _json_default(obj: object) -> object:
    """Convert Path, Decimal, numpy scalars, and other common objects for JSON."""
    if isinstance(obj, Path):
        return str(obj)
    if isinstance(obj, Decimal):
        fval = float(obj)
        return fval if math.isfinite(fval) else str(obj)
    item = getattr(obj, "item", None)
    if callable(item):
        try:
            return item()
        except (TypeError, ValueError):
            pass
    return str(obj)


def _normalize_metric_value(value: object) -> float | int | None:
    """Return a finite JSON number (converting Decimal/numpy scalars), or None."""
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, (float, Decimal)):
        fval = float(value)
        return fval if math.isfinite(fval) else None
    item = getattr(value, "item", None)
    if callable(item):
        try:
            return _normalize_metric_value(item())
        except (TypeError, ValueError):
            return None
    return None


def _normalize_step(step: int | None) -> int | None:
    if step is None or isinstance(step, bool) or not isinstance(step, int):
        return None
    if not (_INT32_MIN <= step <= _INT32_MAX):
        return None
    return step


class Run:
    """Records a run to local JSONL and ships events in one background thread.

    Never raises, blocks, or stops the training script. Any problem becomes one warning.
    """

    def __init__(  # noqa: PLR0913
        self,
        target: str,
        *,
        config: dict[str, Any] | None = None,
        seed: int | None = None,
        url: str | None = None,
        key: str | None = None,
        base_dir: Path | None = None,
        transport: Transport | None = None,
        run_id: str | None = None,
    ) -> None:
        self.id = run_id or str(uuid.uuid4())
        self.target = target
        self._owner_pid = os.getpid()
        self._active = _is_primary_rank()
        self._lock = threading.Lock()
        self._number = 0
        self._warned_write = False
        self._warned_value = False
        self._handle: TextIO | None = None
        self._sender: BackgroundSender | None = None
        self._run_dir = resolve_base_dir(base_dir) / "runs" / self.id

        if not self._active:
            return

        resolved_url, resolved_key = resolve_connection(url, key, base_dir)
        self._warn_if_no_address(resolved_url)
        self._open_file()
        self._sender = BackgroundSender(
            self._run_dir, resolved_url, resolved_key, transport=transport
        )
        commit, dirty, changed_files = read_git_info()
        self._write_event(
            "start",
            {
                "target": target,
                "commit": commit,
                "has_uncommitted_changes": dirty,
                "changed_files": changed_files,
                "seed": seed,
                "settings": dict(config or {}),
                "environment": read_environment(),
                "computer": read_computer_name(),
                # Set by an agent, so that the run is listed under its task.
                "task_id": os.environ.get("RESEARCH_BRIDGE_TASK") or None,
            },
        )
        cleanup_old_sent_runs(base_dir)
        self._sender.start()

    def _warn_if_no_address(self, resolved_url: str | None) -> None:
        global _warned_no_address
        if resolved_url is None and not _warned_no_address:
            _warned_no_address = True
            warnings.warn(
                "No Research Bridge address configured. Writing run to disk only.",
                stacklevel=3,
            )

    def _open_file(self) -> None:
        try:
            self._run_dir.mkdir(parents=True, exist_ok=True)
            self._handle = (self._run_dir / EVENTS_FILE).open("a", encoding="utf-8", buffering=1)
        except OSError as error:
            self._warn_write_once(error)

    def _warn_write_once(self, error: BaseException) -> None:
        if not self._warned_write:
            self._warned_write = True
            warnings.warn(
                f"Research Bridge could not write run events ({error}). Continuing without saving.",
                stacklevel=3,
            )

    def _warn_value_once(self, message: str) -> None:
        if not self._warned_value:
            self._warned_value = True
            warnings.warn(message, stacklevel=3)

    def _can_record(self) -> bool:
        return self._active and os.getpid() == self._owner_pid

    def _write_event(self, kind: str, data: dict[str, Any]) -> None:
        if not self._can_record() or self._handle is None:
            return
        with self._lock:
            self._number += 1
            event: dict[str, Any] = {
                "run_id": self.id,
                "number": self._number,
                "kind": kind,
                "ts": time.time(),
            }
            event.update(data)
            try:
                line = json.dumps(event, separators=(",", ":"), default=_json_default) + "\n"
                self._handle.write(line)
            except (OSError, TypeError, ValueError) as error:
                self._warn_write_once(error)
                return
        if self._sender is not None:
            self._sender.notify()

    def log(self, values: dict[str, Any], step: int | None = None) -> None:
        """Append finite metric values quickly and return without waiting for the network."""
        if not self._can_record() or self._handle is None:
            return
        safe_step = _normalize_step(step)
        if step is not None and safe_step is None:
            self._warn_value_once(
                f"Step {step!r} does not fit in a 32-bit integer and was omitted."
            )
        step_json = "null" if safe_step is None else str(safe_step)
        now = time.time()
        with self._lock:
            try:
                lines: list[str] = []
                for name, value in values.items():
                    clean_value = _normalize_metric_value(value)
                    if clean_value is None:
                        self._warn_value_once(
                            f"Metric {name!r} has non-finite or non-numeric value {value!r} "
                            "and was skipped."
                        )
                        continue
                    self._number += 1
                    lines.append(
                        f'{{"run_id":"{self.id}","number":{self._number},"kind":"metric",'
                        f'"name":{json.dumps(str(name))},"step":{step_json},'
                        f'"value":{clean_value},"ts":{now}}}\n'
                    )
                if lines:
                    self._handle.write("".join(lines))
            except (OSError, TypeError, ValueError) as error:
                self._warn_write_once(error)
                return
        if self._sender is not None:
            self._sender.notify()

    def result(
        self,
        name: str,
        value: object,
        *,
        unit: str | None = None,
        correct_count: int | None = None,
        total_count: int | None = None,
    ) -> None:
        """Record a final named result for this run."""
        safe_value: object = _normalize_metric_value(value)
        if safe_value is None:
            safe_value = _json_default(value)
        self._write_event(
            "result",
            {
                "name": str(name),
                "value": safe_value,
                "unit": unit,
                "correct_count": correct_count,
                "total_count": total_count,
            },
        )

    def file(self, path: str | Path) -> None:
        """Record metadata (name, size, SHA-256, place) for a local file."""
        if not self._can_record():
            return
        file_path = Path(path)
        try:
            digest = hashlib.sha256()
            size = 0
            with file_path.open("rb") as handle:
                for chunk in iter(lambda: handle.read(65536), b""):
                    digest.update(chunk)
                    size += len(chunk)
        except OSError as error:
            self._warn_write_once(error)
            return
        self._write_event(
            "file",
            {
                "name": file_path.name,
                "size": size,
                "sha256": digest.hexdigest(),
                "place": str(file_path.resolve()),
            },
        )

    def predictions(  # noqa: PLR0913
        self,
        ids: Sequence[Any],
        predicted: Sequence[Any],
        expected: Sequence[Any],
        *,
        only_right_or_wrong: bool = False,
        metric: str | None = None,
        sent_score: float | None = None,
        missing_ids: Sequence[Any] | None = None,
    ) -> None:
        """Send predictions in safe chunks so the server can recount the score."""
        global _warned_predictions
        if not self._can_record():
            return
        try:  # generators have no length, and a script must never stop here
            ids, predicted, expected = list(ids), list(predicted), list(expected)
            missing = list(missing_ids) if missing_ids is not None else []
        except TypeError as error:
            warnings.warn(f"predictions() needs three lists ({error}).", stacklevel=2)
            return
        if not (len(ids) == len(predicted) == len(expected)):
            warnings.warn(
                "predictions() received lists of unequal length "
                f"({len(ids)}, {len(predicted)}, {len(expected)}); nothing was silently truncated.",
                stacklevel=2,
            )
            return
        if not _warned_predictions:
            _warned_predictions = True
            mode = (
                "only document IDs and right/wrong"
                if only_right_or_wrong
                else "document IDs, predicted values, and expected values"
            )
            warnings.warn(
                f"Research Bridge will send {mode} for score recounting.",
                stacklevel=2,
            )
        rows = _build_prediction_rows(ids, predicted, expected, only_right_or_wrong)
        for doc_id in missing:
            rows.append({"document_id": str(doc_id), "missing": True})
        for offset in range(0, len(rows), _PREDICTION_CHUNK_SIZE):
            chunk = rows[offset : offset + _PREDICTION_CHUNK_SIZE]
            self._write_event(
                "predictions",
                {
                    "only_right_or_wrong": only_right_or_wrong,
                    "metric": metric,
                    "sent_score": sent_score,
                    "rows": chunk,
                    # The server counts the score only when all parts have arrived.
                    "more": offset + _PREDICTION_CHUNK_SIZE < len(rows),
                },
            )

    def finish(self, *, failed: bool = False, error: str | None = None) -> None:
        """Mark the run finished or failed, flush briefly, and close the file."""
        if not self._can_record():
            return
        if failed:
            self._write_event("fail", {"error": error or ""})
        else:
            self._write_event("finish", {})
        if self._handle is not None:
            try:
                self._handle.flush()
                self._handle.close()
            except OSError:
                pass
            self._handle = None
        if self._sender is not None:
            self._sender.finish()

    def __enter__(self) -> Run:
        return self

    def __exit__(self, exc_type: object, exc: object, tb: object) -> Literal[False]:
        if exc_type is not None:
            self.finish(failed=True, error=type(exc).__name__ if exc is not None else "")
            return False
        self.finish()
        return False


def _build_prediction_rows(
    ids: Sequence[Any],
    predicted: Sequence[Any],
    expected: Sequence[Any],
    only_right_or_wrong: bool,
) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for doc_id, pred, exp in zip(ids, predicted, expected, strict=True):
        right = pred == exp
        if only_right_or_wrong:
            rows.append({"document_id": str(doc_id), "right": bool(right)})
        else:
            rows.append(
                {
                    "document_id": str(doc_id),
                    "predicted": pred,
                    "expected": exp,
                    "right": bool(right),
                }
            )
    return rows


def start(  # noqa: PLR0913
    target: str,
    *,
    config: dict[str, Any] | None = None,
    seed: int | None = None,
    url: str | None = None,
    key: str | None = None,
    base_dir: Path | None = None,
    transport: Transport | None = None,
) -> Run:
    """Start recording a run linked to a ticket key/ID or experiment ID."""
    return Run(
        target,
        config=config,
        seed=seed,
        url=url,
        key=key,
        base_dir=base_dir,
        transport=transport,
    )

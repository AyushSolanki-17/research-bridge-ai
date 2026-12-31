"""Background sender, pending run replay, cleanup, and .rbrun packing."""

from __future__ import annotations

import json
import shutil
import threading
import time
import urllib.error
import urllib.request
import warnings
import zipfile
from pathlib import Path
from typing import Any, Callable, Optional, Tuple  # noqa: UP035

from research_bridge._config import resolve_base_dir, resolve_connection
from research_bridge._otlp import encode_otlp_logs

EVENTS_FILE = "events.jsonl"
OFFSET_FILE = "sent.offset"
RECEIVING_PATH = "/api/otlp/v1/logs"
RETENTION_SECONDS = 14 * 24 * 60 * 60
BATCH_SIZE = 200
MAX_BATCH_BYTES = 4 * 1024 * 1024
REQUEST_TIMEOUT_SECONDS = 10.0

# Use typing.Tuple/Optional here so Python 3.9 can evaluate module-level aliases.
SendResult = Tuple[bool, Optional[int], str]  # noqa: UP006, UP045
Transport = Callable[[str, Optional[str], bytes], SendResult]  # noqa: UP045


def default_transport(url: str, key: str | None, body: bytes) -> SendResult:
    """POST an OTLP JSON payload using Python's standard library."""
    endpoint = f"{url.rstrip('/')}{RECEIVING_PATH}"
    headers = {"Content-Type": "application/json"}
    if key:
        headers["Authorization"] = f"Bearer {key}"
    try:
        request = urllib.request.Request(endpoint, data=body, headers=headers, method="POST")  # noqa: S310
    except ValueError as error:
        return False, 0, f"Invalid server address ({error})"
    try:
        with urllib.request.urlopen(request, timeout=REQUEST_TIMEOUT_SECONDS) as response:  # noqa: S310
            raw = response.read()
            ok = 200 <= response.status < 300  # noqa: PLR2004
            error_detail = _extract_server_errors(raw)
            if ok and error_detail:
                return False, 422, error_detail
            return ok, int(response.status), ""
    except urllib.error.HTTPError as error:
        detail = _read_http_error(error)
        return False, int(error.code), detail
    except (urllib.error.URLError, OSError, TimeoutError, ValueError) as error:
        return False, None, str(error)


def _extract_server_errors(raw: bytes) -> str:
    if not raw:
        return ""
    try:
        data = json.loads(raw)
    except ValueError:
        return ""
    if isinstance(data, dict):
        errors = data.get("errors")
        if isinstance(errors, list) and errors:
            return "; ".join(str(item) for item in errors[:3])
    return ""


def _read_http_error(error: urllib.error.HTTPError) -> str:
    try:
        body = error.read()
        data = json.loads(body)
        if isinstance(data, dict) and data.get("detail"):
            return str(data["detail"])
    except (OSError, ValueError):
        pass
    return str(error.reason)


class BackgroundSender:
    """Single background thread that ships JSONL events from one run directory."""

    def __init__(
        self,
        run_dir: Path,
        url: str | None,
        key: str | None,
        transport: Transport | None = None,
    ) -> None:
        self._run_dir = run_dir
        self._events_path = run_dir / EVENTS_FILE
        self._offset_path = run_dir / OFFSET_FILE
        self._url = url
        self._key = key
        self._transport = transport or default_transport
        self._stop = threading.Event()
        self._wake = threading.Event()
        self._auth_refused = False
        self._stopped_on_error = False
        self._warned_network = False
        self._thread: threading.Thread | None = None

    @property
    def auth_refused(self) -> bool:
        """True if the server answered 401 or 403 and sending stopped."""
        return self._auth_refused

    def start(self) -> None:
        """Start the daemon sender thread."""
        if not self._url or self._thread is not None:
            return
        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()

    def notify(self) -> None:
        """Wake the background thread to send newly written lines."""
        self._wake.set()

    def finish(self, timeout: float = 5.0) -> None:
        """Signal the thread to flush remaining lines and warn if any remain."""
        self._stop.set()
        self._wake.set()
        if self._thread is not None:
            self._thread.join(timeout=timeout)
        remaining = _count_unsent_lines(self._events_path, self._offset_path)
        if remaining > 0 and self._url and not self._auth_refused and not self._stopped_on_error:
            warnings.warn(
                f"{remaining} event(s) are still saved locally at {self._events_path}. "
                "Run `python -m research_bridge send` to finish sending them.",
                stacklevel=2,
            )

    def flush_once(self) -> bool:
        """Send all currently unsent lines in batches. Returns True if caught up."""
        if not self._url or self._auth_refused or self._stopped_on_error:
            return False
        return _flush_run_dir(
            self._run_dir,
            self._url,
            self._key,
            self._transport,
            on_auth_refused=self._handle_auth_refused,
            on_rejected=self._handle_rejected,
            on_error=self._handle_network_error,
        )

    def _loop(self) -> None:
        while not self._stop.is_set() and not self._auth_refused and not self._stopped_on_error:
            self._wake.wait(timeout=0.5)
            self._wake.clear()
            self.flush_once()
        if not self._auth_refused and not self._stopped_on_error:
            self.flush_once()

    def _handle_auth_refused(self, status: int) -> None:
        self._auth_refused = True
        warnings.warn(
            f"Research Bridge refused the script key (HTTP {status}). "
            f"Sending stopped; run files stay at {self._events_path}.",
            stacklevel=2,
        )

    def _handle_rejected(self, status: int, message: str) -> None:
        self._stopped_on_error = True
        warnings.warn(
            f"Research Bridge refused a batch (HTTP {status}: {message}). "
            f"Sending stopped; run files stay at {self._events_path}.",
            stacklevel=2,
        )

    def _handle_network_error(self, message: str) -> None:
        if not self._warned_network:
            self._warned_network = True
            warnings.warn(
                f"Research Bridge could not be reached ({message}). "
                f"Events stay safely in {self._events_path}.",
                stacklevel=2,
            )


def _read_offset(offset_path: Path) -> int:
    try:
        return int(offset_path.read_text(encoding="utf-8").strip() or "0")
    except (OSError, ValueError):
        return 0


def _write_offset(offset_path: Path, value: int) -> None:
    try:
        offset_path.write_text(str(value), encoding="utf-8")
    except OSError:
        return


def _count_unsent_lines(events_path: Path, offset_path: Path) -> int:
    if not events_path.is_file():
        return 0
    try:
        with events_path.open("r", encoding="utf-8") as handle:
            total = sum(1 for _ in handle)
    except OSError:
        return 0
    return max(0, total - _read_offset(offset_path))


def _read_unsent_batch(events_path: Path, start_line: int) -> tuple[list[dict[str, Any]], int]:
    """Read complete JSONL lines from start_line without skipping half-written lines."""
    batch: list[dict[str, Any]] = []
    line_no = 0
    approx_bytes = 0
    if not events_path.is_file():
        return batch, start_line
    try:
        with events_path.open("r", encoding="utf-8") as handle:
            for raw in handle:
                line_no += 1
                if line_no <= start_line:
                    continue
                if not raw.endswith("\n"):
                    # Half-written line at end of file; wait for writer to finish it.
                    line_no -= 1
                    break
                item = _parse_json_line(raw)
                if item is None:
                    # Stop before a damaged/partial line so we never silently skip an event.
                    line_no -= 1
                    break
                line_len = len(raw)
                if batch and (
                    len(batch) >= BATCH_SIZE or approx_bytes + line_len > MAX_BATCH_BYTES
                ):
                    line_no -= 1
                    break
                batch.append(item)
                approx_bytes += line_len
    except OSError:
        return [], start_line
    return batch, line_no


def _parse_json_line(raw: str) -> dict[str, Any] | None:
    stripped = raw.strip()
    if not stripped:
        return None
    try:
        item = json.loads(stripped)
    except ValueError:
        return None
    return item if isinstance(item, dict) else None


def _flush_run_dir(  # noqa: PLR0913
    run_dir: Path,
    url: str,
    key: str | None,
    transport: Transport,
    *,
    on_auth_refused: Callable[[int], None],
    on_rejected: Callable[[int, str], None],
    on_error: Callable[[str], None],
) -> bool:
    events_path = run_dir / EVENTS_FILE
    offset_path = run_dir / OFFSET_FILE
    offset = _read_offset(offset_path)
    while True:
        batch, next_offset = _read_unsent_batch(events_path, offset)
        if not batch:
            return True
        payload = json.dumps(encode_otlp_logs(batch), separators=(",", ":")).encode("utf-8")
        ok, status, reason = transport(url, key, payload)
        if ok:
            offset = next_offset
            _write_offset(offset_path, offset)
            continue
        if status in (401, 403):
            on_auth_refused(int(status))
            return False
        if status is not None and (status == 0 or 400 <= status < 500) and status != 429:  # noqa: PLR2004
            on_rejected(int(status), reason or f"HTTP {status}")
            return False
        on_error(reason or f"HTTP {status}")
        return False


def cleanup_old_sent_runs(base_dir: Path | None = None, now: float | None = None) -> int:
    """Remove fully sent run folders older than 14 days."""
    runs_root = resolve_base_dir(base_dir) / "runs"
    if not runs_root.is_dir():
        return 0
    cutoff = (time.time() if now is None else now) - RETENTION_SECONDS
    removed = 0
    for run_dir in runs_root.iterdir():
        if not run_dir.is_dir():
            continue
        events_path = run_dir / EVENTS_FILE
        offset_path = run_dir / OFFSET_FILE
        if not events_path.is_file() or not offset_path.is_file():
            continue
        try:
            if events_path.stat().st_mtime > cutoff:
                continue
            with events_path.open("r", encoding="utf-8") as handle:
                total_lines = sum(1 for _ in handle)
            if _read_offset(offset_path) >= total_lines:
                shutil.rmtree(run_dir)
                removed += 1
        except OSError:
            continue
    return removed


def send_pending(
    base_dir: Path | None = None,
    url: str | None = None,
    key: str | None = None,
    transport: Transport | None = None,
) -> int:
    """Send all waiting run directories. Returns the number fully caught up."""
    resolved_url, resolved_key = resolve_connection(url, key, base_dir)
    if not resolved_url:
        warnings.warn(
            "No Research Bridge address configured. Set RESEARCH_BRIDGE_URL or config.json.",
            stacklevel=2,
        )
        return 0
    runs_root = resolve_base_dir(base_dir) / "runs"
    if not runs_root.is_dir():
        return 0
    active_transport = transport or default_transport
    sent_count = 0
    for run_dir in sorted(runs_root.iterdir()):
        if not run_dir.is_dir():
            continue
        ok = _flush_run_dir(
            run_dir,
            resolved_url,
            resolved_key,
            active_transport,
            on_auth_refused=lambda status: warnings.warn(
                f"Research Bridge refused the script key (HTTP {status}).", stacklevel=2
            ),
            on_rejected=lambda status, msg: warnings.warn(
                f"Research Bridge refused a batch (HTTP {status}: {msg}).", stacklevel=2
            ),
            on_error=lambda msg: warnings.warn(f"Could not send run: {msg}.", stacklevel=2),
        )
        if ok:
            sent_count += 1
    cleanup_old_sent_runs(base_dir)
    return sent_count


def pack_run(
    run_id_or_path: str,
    output: Path | None = None,
    base_dir: Path | None = None,
) -> Path:
    """Create a .rbrun zip archive for one run folder."""
    candidate = Path(run_id_or_path)
    run_dir = (
        candidate if candidate.is_dir() else resolve_base_dir(base_dir) / "runs" / run_id_or_path
    )
    if not run_dir.is_dir():
        raise FileNotFoundError(f"Run folder not found: {run_dir}")
    target = Path(output) if output is not None else Path(f"{run_dir.name}.rbrun")
    with zipfile.ZipFile(target, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        events_path = run_dir / EVENTS_FILE
        if events_path.is_file():
            archive.write(events_path, arcname=EVENTS_FILE)
    return target

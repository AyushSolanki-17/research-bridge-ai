"""Resolve server address and script key without recording env vars."""

from __future__ import annotations

import json
import os
from pathlib import Path

DEFAULT_BASE_DIR = Path.home() / ".research-bridge"
CONFIG_FILE = "config.json"


def resolve_base_dir(base_dir: Path | None = None) -> Path:
    """Return the local directory where pending runs are stored."""
    if base_dir is not None:
        return Path(base_dir)
    return Path.home() / ".research-bridge"


def resolve_connection(
    url: str | None = None,
    key: str | None = None,
    base_dir: Path | None = None,
) -> tuple[str | None, str | None]:
    """Find (url, key) in order: arguments, environment, then config.json."""
    file_url, file_key = _read_config_file(resolve_base_dir(base_dir) / CONFIG_FILE)
    resolved_url = _first_non_empty(url, os.environ.get("RESEARCH_BRIDGE_URL"), file_url)
    resolved_key = _first_non_empty(key, os.environ.get("RESEARCH_BRIDGE_KEY"), file_key)
    if resolved_url is not None:
        resolved_url = resolved_url.rstrip("/")
    return resolved_url, resolved_key


def _first_non_empty(*values: str | None) -> str | None:
    for value in values:
        if isinstance(value, str) and value.strip():
            return value.strip()
    return None


def _read_config_file(path: Path) -> tuple[str | None, str | None]:
    if not path.is_file():
        return None, None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None, None
    if not isinstance(data, dict):
        return None, None
    raw_url = data.get("url")
    raw_key = data.get("key")
    url = raw_url.strip() if isinstance(raw_url, str) and raw_url.strip() else None
    key = raw_key.strip() if isinstance(raw_key, str) and raw_key.strip() else None
    return url, key

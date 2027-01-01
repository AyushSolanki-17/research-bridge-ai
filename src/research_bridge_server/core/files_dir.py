"""Where uploaded files are kept. The file store and the backup both need it."""

import os
from pathlib import Path


def default_files_dir() -> Path:
    """Return FILES_DIR from the environment, or ~/.research-bridge/files."""
    raw = os.environ.get("FILES_DIR", "").strip()
    if raw:
        return Path(raw).resolve()
    return Path.home() / ".research-bridge" / "files"

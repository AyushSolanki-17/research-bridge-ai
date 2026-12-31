"""Opens .rbrun archives in memory. Nothing is ever unpacked to disk."""

import io
import zipfile
import zlib
from pathlib import PurePosixPath

from research_bridge_server.run_ingestion.exceptions import FileUnusable

MAX_UNPACKED_BYTES = 200 * 1024 * 1024
_ALLOWED_FILES = frozenset({"events.jsonl", "sent.offset", "manifest.json"})
_CHUNK_BYTES = 65_536


_TOO_MUCH_DATA = "The archive unpacks to too much data. Split it into smaller files."


def read_events_file(data: bytes) -> bytes:
    """Return the events.jsonl of an .rbrun archive. Raises FileUnusable."""
    try:
        archive = zipfile.ZipFile(io.BytesIO(data), "r")
    except (zipfile.BadZipFile, OSError, EOFError, zlib.error, RuntimeError) as error:
        raise FileUnusable("This .rbrun file is not a valid zip archive.") from error

    events_bytes: bytes | None = None
    total_unpacked = 0
    with archive:
        for info in archive.infolist():
            name = _validate_archive_entry(info)
            remaining = MAX_UNPACKED_BYTES - total_unpacked
            content = _read_zip_entry_bounded(archive, info, remaining)
            total_unpacked += len(content)
            if name == "events.jsonl":
                events_bytes = content

    if events_bytes is None:
        raise FileUnusable("Archive does not contain events.jsonl.")
    return events_bytes


def _validate_archive_entry(info: zipfile.ZipInfo) -> str:
    name = info.filename
    if "\\" in name or name.startswith("/") or name.startswith("\\"):
        raise FileUnusable(f"Archive contains an unsafe path: {name}.")
    parts = PurePosixPath(name).parts
    if not parts or ".." in parts or ":" in parts[0]:
        raise FileUnusable(f"Archive contains an unsafe path: {name}.")
    if name not in _ALLOWED_FILES:
        raise FileUnusable(f"Archive contains an unknown file: {name}.")
    return name


def _read_zip_entry_bounded(
    archive: zipfile.ZipFile, info: zipfile.ZipInfo, remaining: int
) -> bytes:
    if info.file_size > remaining:
        raise FileUnusable(_TOO_MUCH_DATA)
    chunks: list[bytes] = []
    read_total = 0
    try:
        with archive.open(info, "r") as handle:
            while True:
                chunk = handle.read(_CHUNK_BYTES)
                if not chunk:
                    break
                read_total += len(chunk)
                if read_total > remaining:
                    raise FileUnusable(
                        "The archive unpacks to too much data. Split it into smaller files."
                    )
                chunks.append(chunk)
    except (zipfile.BadZipFile, OSError, EOFError, zlib.error, RuntimeError) as error:
        raise FileUnusable("This .rbrun archive is damaged and could not be read.") from error
    return b"".join(chunks)

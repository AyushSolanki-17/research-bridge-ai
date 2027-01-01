"""Content-addressed file storage under FILES_DIR with size and type rules."""

import hashlib
from pathlib import Path

from research_bridge_server.files.exceptions import FileTooLarge, UnsupportedFileType

MAX_FILE_BYTES = 20 * 1024 * 1024  # 20 MB

ALLOWED_CONTENT_TYPES: frozenset[str] = frozenset(
    {
        "text/plain",
        "text/markdown",
        "text/html",
        "text/csv",
        "application/json",
        "application/pdf",
        "image/png",
        "image/jpeg",
        "image/svg+xml",
        "image/webp",
        "application/octet-stream",
    }
)

_MIN_DIGEST_LEN = 4
_BLOCKED_EXTENSIONS: frozenset[str] = frozenset(
    {".exe", ".dll", ".bat", ".cmd", ".com", ".msi", ".sh", ".ps1", ".dylib", ".so"}
)


def check_file_type(filename: str, content_type: str) -> None:
    """Refuse disallowed media types and executable extensions."""
    suffix = Path(filename).suffix.lower()
    if suffix in _BLOCKED_EXTENSIONS:
        raise UnsupportedFileType(f"Files with extension '{suffix}' are not allowed.")
    media = content_type.split(";", 1)[0].strip().lower()
    if media and media not in ALLOWED_CONTENT_TYPES:
        raise UnsupportedFileType(f"Content type '{media}' is not allowed.")


class FileStore:
    """Stores blobs under <root>/<sha256[:2]>/<sha256>."""

    def __init__(self, root: Path) -> None:
        self._root = root

    @property
    def root(self) -> Path:
        """Root directory where content-addressed files live."""
        return self._root

    def put(self, content: bytes) -> tuple[str, int]:
        """Store bytes after checking the 20 MB limit. Returns (sha256, size_bytes)."""
        size = len(content)
        if size > MAX_FILE_BYTES:
            raise FileTooLarge("File is larger than the 20 MB limit.")
        digest = hashlib.sha256(content).hexdigest()
        target = self._path_for(digest)
        if not target.exists():
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(content)
        return digest, size

    def get(self, digest: str) -> bytes | None:
        """Return stored bytes for digest, or None if missing."""
        path = self._path_for(digest)
        if not path.is_file():
            return None
        return path.read_bytes()

    def _path_for(self, digest: str) -> Path:
        if len(digest) < _MIN_DIGEST_LEN or not all(ch in "0123456789abcdef" for ch in digest):
            raise ValueError("Invalid SHA-256 digest.")
        return self._root / digest[:2] / digest

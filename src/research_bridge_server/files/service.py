"""Service wrapper around content-addressed file storage."""

from pathlib import Path

from research_bridge_server.core.files_dir import default_files_dir
from research_bridge_server.files.secrets_scan import scan_for_secrets
from research_bridge_server.files.store import FileStore, check_file_type


class FileService:
    """Validates and stores files in the content-addressed store."""

    def __init__(self, store: FileStore | None = None) -> None:
        self._store = store or FileStore(default_files_dir())

    @property
    def root(self) -> Path:
        """Root folder of the file store."""
        return self._store.root

    def save(self, filename: str, content_type: str, content: bytes) -> tuple[str, int]:
        """Check file type, scan for secrets, enforce 20 MB limit and store."""
        check_file_type(filename, content_type)
        scan_for_secrets(content)
        return self._store.put(content)

    def read(self, digest: str) -> bytes | None:
        """Return stored bytes for a SHA-256 digest, or None if missing."""
        return self._store.get(digest)

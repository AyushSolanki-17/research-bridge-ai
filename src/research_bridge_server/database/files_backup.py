"""Saves the uploaded files beside a database backup, and puts them back."""

import tarfile
from pathlib import Path


def backup_files(files_dir: Path, archive_path: Path) -> Path:
    """Write a tar.gz backup containing all stored files under files_dir."""
    archive_path.parent.mkdir(parents=True, exist_ok=True)
    with tarfile.open(archive_path, "w:gz") as tar:
        if files_dir.exists():
            for entry in sorted(files_dir.rglob("*")):
                if entry.is_file():
                    tar.add(entry, arcname=str(entry.relative_to(files_dir)))
    return archive_path


def restore_files(archive_path: Path, files_dir: Path) -> None:
    """Extract a backup archive safely into files_dir."""
    files_dir.mkdir(parents=True, exist_ok=True)
    root = files_dir.resolve()
    with tarfile.open(archive_path, "r:gz") as tar:
        for member in tar.getmembers():
            if not member.isfile():
                continue
            destination = (root / member.name).resolve()
            if not destination.is_relative_to(root):
                raise ValueError(f"Refusing unsafe path in backup archive: {member.name}")
            if destination.is_file():
                # Named by its content, so what is there is already right.
                continue
            extracted = tar.extractfile(member)
            if extracted is None:
                continue
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_bytes(extracted.read())

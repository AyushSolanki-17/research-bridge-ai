"""Read Git commit and changed files directly from .git without starting any program."""

from __future__ import annotations

import hashlib
import importlib.metadata
import os
import platform
import socket
import struct
import sys
from pathlib import Path
from typing import Any

_INDEX_HEADER_SIZE = 12
_INDEX_ENTRY_FIXED_SIZE = 62
_EXTENDED_FLAG_BIT = 0x4000
_BLOB_ID_START = 40
_BLOB_ID_SIZE = 20
_NAME_MASK = 0x0FFF


def read_git_info(start_dir: Path | None = None) -> tuple[str | None, bool, list[str]]:
    """Read (commit, has_uncommitted_changes, changed_files) directly from .git."""
    git_dir = _find_git_dir(start_dir or Path.cwd())
    if git_dir is None:
        return None, False, []
    commit = _read_head_commit(git_dir)
    work_tree = _work_tree_for(git_dir)
    changed = _read_modified_files_from_index(git_dir / "index", work_tree)
    return commit, bool(changed), changed


def _work_tree_for(git_dir: Path) -> Path:
    if git_dir.name == ".git":
        return git_dir.parent
    return Path.cwd()


def _read_modified_files_from_index(index_path: Path, work_tree: Path) -> list[str]:
    """Compare Git index entries (DIRC v2/v3) against working tree stats without git."""
    data = _read_dirc_bytes(index_path)
    if data is None:
        return []
    version, entry_count = struct.unpack(">II", data[4:12])
    if version not in (2, 3):
        return []
    changed: list[str] = []
    pos = _INDEX_HEADER_SIZE
    for _ in range(entry_count):
        if pos + _INDEX_ENTRY_FIXED_SIZE > len(data):
            break
        blob_id = data[pos + _BLOB_ID_START : pos + _BLOB_ID_START + _BLOB_ID_SIZE]
        rel_path, mtime_sec, file_size, pos = _parse_index_entry(data, pos, version)
        if rel_path is None:
            break
        if _is_working_file_changed(work_tree / rel_path, mtime_sec, file_size, blob_id):
            changed.append(rel_path)
    return changed


def _read_dirc_bytes(index_path: Path) -> bytes | None:
    if not index_path.is_file():
        return None
    try:
        data = index_path.read_bytes()
    except OSError:
        return None
    if len(data) < _INDEX_HEADER_SIZE or data[:4] != b"DIRC":
        return None
    return data


def _parse_index_entry(data: bytes, pos: int, version: int) -> tuple[str | None, int, int, int]:
    header = struct.unpack(">IIIIIIIIII20sH", data[pos : pos + _INDEX_ENTRY_FIXED_SIZE])
    mtime_sec = int(header[2])
    file_size = int(header[9])
    flags = int(header[11])
    name_start = pos + _INDEX_ENTRY_FIXED_SIZE
    if version == 3 and (flags & _EXTENDED_FLAG_BIT):  # noqa: PLR2004
        name_start += 2
    name_len = flags & _NAME_MASK
    if name_len < _NAME_MASK:
        raw_name = data[name_start : name_start + name_len]
        entry_end = name_start + name_len
    else:
        nul_pos = data.find(b"\x00", name_start)
        if nul_pos == -1:
            return None, 0, 0, len(data)
        raw_name = data[name_start:nul_pos]
        entry_end = nul_pos
    # Entries are padded with 1-8 NUL bytes to an 8-byte boundary.
    entry_size = ((entry_end - pos) + 8) & ~7
    rel_path = raw_name.decode("utf-8", errors="replace")
    return rel_path, mtime_sec, file_size, pos + entry_size


def _is_working_file_changed(
    path: Path, index_mtime_sec: int, index_size: int, blob_id: bytes
) -> bool:
    try:
        stat = os.lstat(path)  # git records a link itself, not the file it points to
        if stat.st_size != index_size:
            return True
        if int(stat.st_mtime) == index_mtime_sec:
            return False
        return _blob_id_of(path) != blob_id  # only touched, or changed without a new size
    except OSError:
        return True


def _blob_id_of(path: Path) -> bytes:
    """The name git gives this content."""
    content = os.fsencode(os.readlink(path)) if path.is_symlink() else path.read_bytes()
    return hashlib.sha1(b"blob %d\0" % len(content) + content).digest()  # noqa: S324


def _find_git_dir(start: Path) -> Path | None:
    current = start.resolve()
    for directory in (current, *current.parents):
        candidate = directory / ".git"
        if candidate.is_dir():
            return candidate
        if candidate.is_file():
            resolved = _follow_gitdir_file(candidate)
            if resolved is not None:
                return resolved
    return None


def _follow_gitdir_file(git_file: Path) -> Path | None:
    try:
        line = git_file.read_text(encoding="utf-8").strip()
    except OSError:
        return None
    prefix = "gitdir:"
    if not line.startswith(prefix):
        return None
    target = Path(line[len(prefix) :].strip())
    if not target.is_absolute():
        target = (git_file.parent / target).resolve()
    return target if target.is_dir() else None


def _read_head_commit(git_dir: Path) -> str | None:
    head_path = git_dir / "HEAD"
    try:
        head = head_path.read_text(encoding="utf-8").strip()
    except OSError:
        return None
    if not head.startswith("ref: "):
        return head if head else None
    ref = head[5:].strip()
    common_dir = _read_common_dir(git_dir)
    for base in (git_dir, common_dir):
        ref_file = base / ref
        if ref_file.is_file():
            try:
                value = ref_file.read_text(encoding="utf-8").strip()
                if value:
                    return value
            except OSError:
                continue
        packed = _lookup_packed_ref(base / "packed-refs", ref)
        if packed is not None:
            return packed
    return None


def _read_common_dir(git_dir: Path) -> Path:
    common_file = git_dir / "commondir"
    if common_file.is_file():
        try:
            rel = common_file.read_text(encoding="utf-8").strip()
            target = (git_dir / rel).resolve()
            if target.is_dir():
                return target
        except OSError:
            pass
    return git_dir


def _lookup_packed_ref(packed_path: Path, ref: str) -> str | None:
    if not packed_path.is_file():
        return None
    try:
        lines = packed_path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return None
    for line in lines:
        if line.startswith("#") or line.startswith("^"):
            continue
        parts = line.split(" ", 1)
        if len(parts) == 2 and parts[1].strip() == ref:  # noqa: PLR2004
            return parts[0].strip()
    return None


def read_environment() -> dict[str, Any]:
    """Record Python, installed packages, and GPU if readable without a program.

    Never records environment variables, command line arguments, source code, or data.
    """
    packages = _list_packages()
    info: dict[str, Any] = {
        "python": platform.python_version(),
        "platform": sys.platform,
        "packages": packages,
    }
    gpu = _read_gpu_without_program()
    if gpu is not None:
        info["gpu"] = gpu
    return info


def read_computer_name() -> str | None:
    """Return the hostname of this machine, or None."""
    try:
        return socket.gethostname()
    except OSError:
        return None


def _list_packages() -> list[str]:
    items: list[str] = []
    try:
        for dist in importlib.metadata.distributions():
            name = dist.metadata.get("Name")
            if name:
                items.append(f"{name}=={dist.version}")
    except OSError:
        return []
    items.sort()
    return items


def _read_gpu_without_program() -> str | None:
    gpu_dir = Path("/proc/driver/nvidia/gpus")
    if not gpu_dir.is_dir():
        return None
    try:
        for entry in sorted(gpu_dir.iterdir()):
            info_file = entry / "information"
            if info_file.is_file():
                for line in info_file.read_text(encoding="utf-8").splitlines():
                    if line.lower().startswith("model:"):
                        return line.split(":", 1)[1].strip()
    except OSError:
        return None
    return None

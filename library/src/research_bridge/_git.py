"""Read Git commit and changed files directly from .git without starting any program."""

from __future__ import annotations

import hashlib
import importlib.metadata
import os
import platform
import socket
import stat
import struct
import sys
from pathlib import Path
from typing import Any

from research_bridge._git_state import (
    find_untracked_files,
    read_head_tree_blobs,
    tracks_file_permissions,
)

_INDEX_HEADER_SIZE = 12
_INDEX_ENTRY_FIXED_SIZE = 62
_EXTENDED_FLAG_BIT = 0x4000
_BLOB_ID_START = 40
_BLOB_ID_SIZE = 20
_NAME_MASK = 0x0FFF
_READ_STEP = 1024 * 1024
_MODE_GITLINK = 0o160000


def read_git_info(start_dir: Path | None = None) -> tuple[str | None, bool, list[str]]:
    """Read (commit, has_uncommitted_changes, changed_files) directly from .git.

    Detects:
    - working-tree modifications & deletions (DIRC index v2, v3, and v4)
    - staged changes & deletions (comparing index against HEAD tree, loose or packed)
    - untracked files (respecting .gitignore, .git/info/exclude, and global excludesFile)
    - linked worktrees and submodules

    If the index format or HEAD tree cannot be read, reports has_uncommitted_changes=True
    rather than falsely reporting a clean tree.
    """
    try:
        return _read_git_state(start_dir or Path.cwd())
    except Exception:  # noqa: BLE001 (a damaged repository must never stop the script)
        return None, True, []


def _read_git_state(start_dir: Path) -> tuple[str | None, bool, list[str]]:
    located = _find_git_dir(start_dir)
    if located is None:
        return None, False, []
    work_tree, git_dir = located
    common_dir = _read_common_dir(git_dir)
    commit = _read_head_commit(git_dir)

    parsed_index = _read_index(git_dir / "index")
    if parsed_index is None:
        return commit, True, []

    check_permissions = tracks_file_permissions(common_dir)
    changed_set: set[str] = set()
    tracked_paths: set[str] = set()
    submodule_dirs: set[str] = set()
    index_blobs: dict[str, tuple[int, bytes]] = {}
    for rel_path, mode, mtime_sec, file_size, blob_id in parsed_index:
        tracked_paths.add(rel_path)
        index_blobs[rel_path] = (mode, blob_id)
        if mode == _MODE_GITLINK:
            submodule_dirs.add(rel_path)
            continue
        path = work_tree / rel_path
        if _is_working_file_changed(path, mtime_sec, file_size, blob_id) or (
            check_permissions and _is_permission_changed(path, mode)
        ):
            changed_set.add(rel_path)

    staged = _staged_changes(common_dir, commit, index_blobs)
    if staged is None:
        # HEAD tree could not be read: never claim clean.
        return commit, True, sorted(changed_set)
    changed_set.update(staged)

    changed_set.update(find_untracked_files(work_tree, common_dir, tracked_paths, submodule_dirs))
    changed = sorted(changed_set)
    return commit, bool(changed), changed


def _staged_changes(
    common_dir: Path, commit: str | None, index_blobs: dict[str, tuple[int, bytes]]
) -> set[str] | None:
    if commit is None:
        return set(index_blobs)
    head_blobs = read_head_tree_blobs(common_dir, commit)
    if head_blobs is None:
        return None
    staged = {path for path, entry in index_blobs.items() if head_blobs.get(path) != entry}
    staged.update(path for path in head_blobs if path not in index_blobs)
    return staged


def _read_index(index_path: Path) -> list[tuple[str, int, int, int, bytes]] | None:
    """Parse DIRC index v2, v3, or v4. Returns None if version is unsupported."""
    if not index_path.is_file():
        return []
    data = _read_dirc_bytes(index_path)
    if data is None:
        return None
    version, entry_count = struct.unpack(">II", data[4:12])
    if version not in (2, 3, 4):
        return None

    entries: list[tuple[str, int, int, int, bytes]] = []
    pos = _INDEX_HEADER_SIZE
    prev_path = ""
    for _ in range(entry_count):
        if pos + _INDEX_ENTRY_FIXED_SIZE > len(data):
            return None
        blob_id = data[pos + _BLOB_ID_START : pos + _BLOB_ID_START + _BLOB_ID_SIZE]
        parsed = _parse_index_entry(data, pos, version, prev_path)
        if parsed is None:
            return None
        rel_path, mode, mtime_sec, file_size, pos = parsed
        prev_path = rel_path
        entries.append((rel_path, mode, mtime_sec, file_size, blob_id))
    return entries


def _read_dirc_bytes(index_path: Path) -> bytes | None:
    try:
        data = index_path.read_bytes()
    except OSError:
        return None
    if len(data) < _INDEX_HEADER_SIZE or data[:4] != b"DIRC":
        return None
    return data


def _read_varint(data: bytes, pos: int) -> tuple[int, int] | None:
    if pos >= len(data):
        return None
    byte = data[pos]
    pos += 1
    value = byte & 0x7F
    while byte & 0x80:
        if pos >= len(data):
            return None
        byte = data[pos]
        pos += 1
        value = ((value + 1) << 7) | (byte & 0x7F)
    return value, pos


def _parse_index_entry(
    data: bytes, pos: int, version: int, prev_path: str
) -> tuple[str, int, int, int, int] | None:
    header = struct.unpack(">IIIIIIIIII20sH", data[pos : pos + _INDEX_ENTRY_FIXED_SIZE])
    mtime_sec = int(header[2])
    mode = int(header[6])
    file_size = int(header[9])
    flags = int(header[11])
    name_start = pos + _INDEX_ENTRY_FIXED_SIZE
    if version >= 3 and (flags & _EXTENDED_FLAG_BIT):  # noqa: PLR2004
        name_start += 2

    if version == 4:  # noqa: PLR2004
        varint = _read_varint(data, name_start)
        if varint is None:
            return None
        strip_len, suffix_start = varint
        nul_pos = data.find(b"\x00", suffix_start)
        if nul_pos == -1:
            return None
        suffix = data[suffix_start:nul_pos].decode("utf-8", errors="replace")
        keep = max(0, len(prev_path) - strip_len)
        rel_path = f"{prev_path[:keep]}{suffix}"
        return rel_path, mode, mtime_sec, file_size, nul_pos + 1

    name_len = flags & _NAME_MASK
    if name_len < _NAME_MASK:
        raw_name = data[name_start : name_start + name_len]
        entry_end = name_start + name_len
    else:
        nul_pos = data.find(b"\x00", name_start)
        if nul_pos == -1:
            return None
        raw_name = data[name_start:nul_pos]
        entry_end = nul_pos
    entry_size = ((entry_end - pos) + 8) & ~7
    rel_path = raw_name.decode("utf-8", errors="replace")
    return rel_path, mode, mtime_sec, file_size, pos + entry_size


def _is_working_file_changed(
    path: Path, index_mtime_sec: int, index_size: int, blob_id: bytes
) -> bool:
    try:
        info = os.lstat(path)  # git records a link itself, not the file it points to
        if info.st_size != index_size:
            return True
        if int(info.st_mtime) == index_mtime_sec:
            return False
        return _blob_id_of(path) != blob_id  # only touched, or changed without a new size
    except OSError:
        return True


def _is_permission_changed(path: Path, index_mode: int) -> bool:
    try:
        mode = os.lstat(path).st_mode
    except OSError:
        return True
    return stat.S_ISREG(mode) and bool(mode & stat.S_IXUSR) != bool(index_mode & stat.S_IXUSR)


def _blob_id_of(path: Path) -> bytes:
    """The name git gives this content."""
    if path.is_symlink():
        content = os.fsencode(os.readlink(path))
        return hashlib.sha1(b"blob %d\0" % len(content) + content).digest()  # noqa: S324
    digest = hashlib.sha1(b"blob %d\0" % path.stat().st_size)  # noqa: S324
    with path.open("rb") as file:
        while chunk := file.read(_READ_STEP):  # tracked files can be large
            digest.update(chunk)
    return digest.digest()


def _find_git_dir(start: Path) -> tuple[Path, Path] | None:
    current = start.resolve()
    for directory in (current, *current.parents):
        candidate = directory / ".git"
        if candidate.is_dir():
            return directory, candidate
        if candidate.is_file():
            resolved = _follow_gitdir_file(candidate)
            if resolved is not None:
                return directory, resolved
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

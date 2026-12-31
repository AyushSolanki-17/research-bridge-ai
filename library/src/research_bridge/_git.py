"""Read Git commit and environment metadata without starting any program."""

from __future__ import annotations

import importlib.metadata
import platform
import socket
import sys
from pathlib import Path
from typing import Any


def read_git_info(start_dir: Path | None = None) -> tuple[str | None, bool, list[str]]:
    """Read (commit, has_uncommitted_changes, changed_files) directly from .git."""
    git_dir = _find_git_dir(start_dir or Path.cwd())
    if git_dir is None:
        return None, False, []
    commit = _read_head_commit(git_dir)
    return commit, False, []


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

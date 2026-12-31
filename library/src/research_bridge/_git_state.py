"""Helpers for reading HEAD trees (loose objects) and .gitignore rules without git."""

from __future__ import annotations

import fnmatch
import os
import zlib
from pathlib import Path

_MODE_DIR = b"40000"


def read_head_tree_blobs(common_dir: Path, commit_hex: str) -> dict[str, bytes] | None:
    """Return {rel_posix_path: 20-byte-sha1} for a commit's tree, or None if unavailable."""
    commit_obj = _read_loose_object(common_dir, commit_hex)
    if commit_obj is None or commit_obj[0] != b"commit":
        return None
    tree_hex = _parse_tree_hex(commit_obj[1])
    if tree_hex is None:
        return None
    blobs: dict[str, bytes] = {}
    if not _walk_tree(common_dir, tree_hex, "", blobs):
        return None
    return blobs


def _read_loose_object(common_dir: Path, oid_hex: str) -> tuple[bytes, bytes] | None:
    if len(oid_hex) != 40:  # noqa: PLR2004
        return None
    path = common_dir / "objects" / oid_hex[:2] / oid_hex[2:]
    if not path.is_file():
        return None
    try:
        raw = zlib.decompress(path.read_bytes())
    except (OSError, zlib.error):
        return None
    nul = raw.find(b"\x00")
    if nul == -1:
        return None
    kind = raw[:nul].split(b" ", 1)[0]
    return kind, raw[nul + 1 :]


def _parse_tree_hex(commit_body: bytes) -> str | None:
    for line in commit_body.splitlines():
        if not line:
            break
        if line.startswith(b"tree "):
            return line[5:].strip().decode("ascii", errors="ignore")
    return None


def _walk_tree(common_dir: Path, tree_hex: str, prefix: str, blobs: dict[str, bytes]) -> bool:
    obj = _read_loose_object(common_dir, tree_hex)
    if obj is None or obj[0] != b"tree":
        return False
    body = obj[1]
    pos = 0
    total = len(body)
    while pos < total:
        space = body.find(b" ", pos)
        if space == -1:
            return False
        mode = body[pos:space]
        nul = body.find(b"\x00", space + 1)
        if nul == -1 or nul + 21 > total:
            return False
        name = body[space + 1 : nul].decode("utf-8", errors="replace")
        sha = body[nul + 1 : nul + 21]
        pos = nul + 21
        rel = f"{prefix}{name}"
        if mode == _MODE_DIR:
            if not _walk_tree(common_dir, sha.hex(), f"{rel}/", blobs):
                return False
        else:
            blobs[rel] = sha
    return True


class _IgnoreRule:
    __slots__ = ("anchored", "base_prefix", "dir_only", "negated", "pattern")

    def __init__(self, base_prefix: str, raw_line: str) -> None:
        line = raw_line.rstrip("\r\n")
        self.negated = line.startswith("!")
        if self.negated:
            line = line[1:]
        self.dir_only = line.endswith("/")
        if self.dir_only:
            line = line[:-1]
        self.anchored = line.startswith("/") or ("/" in line)
        self.pattern = line.lstrip("/")
        self.base_prefix = base_prefix

    def matches(self, rel_path: str, *, is_dir: bool) -> bool:
        if self.dir_only and not is_dir:
            return False
        if self.base_prefix:
            if not rel_path.startswith(self.base_prefix):
                return False
            local = rel_path[len(self.base_prefix) :]
        else:
            local = rel_path
        if self.anchored:
            return fnmatch.fnmatch(local, self.pattern)
        basename = local.rsplit("/", 1)[-1]
        return fnmatch.fnmatch(basename, self.pattern)


def _load_ignore_rules(path: Path, base_prefix: str) -> list[_IgnoreRule]:
    if not path.is_file():
        return []
    try:
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return []
    rules: list[_IgnoreRule] = []
    for raw in lines:
        stripped = raw.strip()
        if not stripped or stripped.startswith("#"):
            continue
        rules.append(_IgnoreRule(base_prefix, stripped))
    return rules


def _is_ignored(rel_path: str, *, is_dir: bool, rules: list[_IgnoreRule]) -> bool:
    ignored = False
    for rule in rules:
        if rule.matches(rel_path, is_dir=is_dir):
            ignored = not rule.negated
    return ignored


def find_untracked_files(work_tree: Path, common_dir: Path, tracked_paths: set[str]) -> list[str]:
    """Walk work_tree and list untracked files not matched by .gitignore or info/exclude."""
    base_rules = _load_ignore_rules(common_dir / "info" / "exclude", "")
    untracked: list[str] = []
    dir_rules_cache: dict[str, list[_IgnoreRule]] = {"": base_rules}

    for root, dirs, files in os.walk(work_tree):
        root_path = Path(root)
        rel_root = "" if root_path == work_tree else root_path.relative_to(work_tree).as_posix()
        prefix = f"{rel_root}/" if rel_root else ""
        parent_rel = "" if "/" not in rel_root else rel_root.rsplit("/", 1)[0]
        inherited = dir_rules_cache.get(rel_root, dir_rules_cache.get(parent_rel, base_rules))
        local_rules = inherited + _load_ignore_rules(root_path / ".gitignore", prefix)
        dir_rules_cache[rel_root] = local_rules

        kept_dirs: list[str] = []
        for dirname in sorted(dirs):
            if dirname == ".git":
                continue
            rel_dir = f"{prefix}{dirname}"
            if _is_ignored(rel_dir, is_dir=True, rules=local_rules):
                continue
            kept_dirs.append(dirname)
        dirs[:] = kept_dirs

        for filename in sorted(files):
            rel_file = f"{prefix}{filename}"
            if rel_file in tracked_paths:
                continue
            if _is_ignored(rel_file, is_dir=False, rules=local_rules):
                continue
            untracked.append(rel_file)
    return untracked

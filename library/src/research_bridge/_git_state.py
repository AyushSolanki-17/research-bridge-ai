"""Helpers for reading HEAD trees (loose or packed) and .gitignore rules without git."""

from __future__ import annotations

import os
import re
from pathlib import Path

from research_bridge._git_pack import read_object

_MODE_DIR = b"40000"


def read_head_tree_blobs(common_dir: Path, commit_hex: str) -> dict[str, tuple[int, bytes]] | None:
    """Return {rel_posix_path: (mode, 20-byte-sha1)} for a commit's tree, or None if unavailable."""
    commit_obj = read_object(common_dir, commit_hex)
    if commit_obj is None or commit_obj[0] != b"commit":
        return None
    tree_hex = _parse_tree_hex(commit_obj[1])
    if tree_hex is None:
        return None
    blobs: dict[str, tuple[int, bytes]] = {}
    if not _walk_tree(common_dir, tree_hex, "", blobs):
        return None
    return blobs


def _parse_tree_hex(commit_body: bytes) -> str | None:
    for line in commit_body.splitlines():
        if not line:
            break
        if line.startswith(b"tree "):
            return line[5:].strip().decode("ascii", errors="ignore")
    return None


def _walk_tree(
    common_dir: Path, tree_hex: str, prefix: str, blobs: dict[str, tuple[int, bytes]]
) -> bool:
    obj = read_object(common_dir, tree_hex)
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
            blobs[rel] = (int(mode, 8), sha)
    return True


def _strip_trailing_spaces(line: str) -> str:
    """Strip unescaped trailing spaces as gitignore specifies."""
    end = len(line)
    while end > 0 and line[end - 1] == " ":
        # Keep space if preceded by an odd number of backslashes.
        slashes = 0
        idx = end - 2
        while idx >= 0 and line[idx] == "\\":
            slashes += 1
            idx -= 1
        if slashes % 2 == 1:
            break
        end -= 1
    return line[:end]


def _translate_gitignore_pattern(pattern: str) -> str:
    """Translate a gitignore glob into a regex where '*' does not cross '/'."""
    out: list[str] = []
    i = 0
    n = len(pattern)
    while i < n:
        ch = pattern[i]
        if ch == "\\" and i + 1 < n:
            out.append(re.escape(pattern[i + 1]))
            i += 2
        elif ch == "*":
            i = _translate_star(pattern, i, out)
        elif ch == "?":
            out.append("[^/]")
            i += 1
        elif ch == "[":
            end = pattern.find("]", i + 1)
            if end == -1:
                out.append(re.escape(ch))
                i += 1
            else:
                body = pattern[i + 1 : end]
                if body.startswith("!"):
                    body = "^" + body[1:]
                out.append(f"[{body}]")
                i = end + 1
        else:
            out.append(re.escape(ch))
            i += 1
    return "".join(out)


def _translate_star(pattern: str, i: int, out: list[str]) -> int:
    n = len(pattern)
    if i + 1 < n and pattern[i + 1] == "*":
        # Handle "**/" (zero or more directories), "/**" (everything inside), or "**".
        if i + 2 < n and pattern[i + 2] == "/":
            out.append("(?:.*/)?")
            return i + 3
        out.append(".*")
        return i + 2
    out.append("[^/]*")
    return i + 1


class _IgnoreRule:
    __slots__ = ("anchored", "base_prefix", "dir_only", "negated", "regex")

    def __init__(self, base_prefix: str, raw_line: str) -> None:
        line = _strip_trailing_spaces(raw_line.rstrip("\r\n"))
        self.negated = line.startswith("!")
        if self.negated:
            line = line[1:]
        self.dir_only = line.endswith("/")
        if self.dir_only:
            line = line[:-1]
        self.anchored = line.startswith("/") or ("/" in line)
        pattern = line.lstrip("/")
        self.base_prefix = base_prefix
        translated = _translate_gitignore_pattern(pattern)
        if self.anchored:
            self.regex = re.compile(rf"^{translated}$")
        else:
            self.regex = re.compile(rf"^(?:.*/)?{translated}$")

    def matches(self, rel_path: str, *, is_dir: bool) -> bool:
        if self.dir_only and not is_dir:
            return False
        if self.base_prefix:
            if not rel_path.startswith(self.base_prefix):
                return False
            local = rel_path[len(self.base_prefix) :]
        else:
            local = rel_path
        return self.regex.match(local) is not None


def _load_ignore_rules(path: Path, base_prefix: str) -> list[_IgnoreRule]:
    if not path.is_file():
        return []
    try:
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return []
    rules: list[_IgnoreRule] = []
    for raw in lines:
        if not raw or raw.startswith("#"):
            continue
        rules.append(_IgnoreRule(base_prefix, raw))
    return rules


def _read_config_excludes_file(config_path: Path) -> Path | None:
    if not config_path.is_file():
        return None
    try:
        lines = config_path.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return None
    in_core = False
    for raw in lines:
        line = raw.strip()
        if line.startswith("[") and line.endswith("]"):
            in_core = line[1:-1].strip().lower() == "core"
            continue
        if in_core and "=" in line:
            key, val = line.split("=", 1)
            if key.strip().lower() == "excludesfile":
                cleaned = val.strip().strip('"').strip("'")
                if cleaned:
                    return Path(os.path.expanduser(cleaned))
    return None


def _global_excludes_path(common_dir: Path) -> Path:
    candidates = [
        common_dir / "config",
        Path.home() / ".config" / "git" / "config",
        Path.home() / ".gitconfig",
    ]
    for cfg in candidates:
        found = _read_config_excludes_file(cfg)
        if found is not None:
            return found
    xdg = os.environ.get("XDG_CONFIG_HOME")
    if xdg:
        return Path(xdg) / "git" / "ignore"
    return Path.home() / ".config" / "git" / "ignore"


def tracks_file_permissions(common_dir: Path) -> bool:
    """False where git was told to ignore the executable bit (core.fileMode = false)."""
    try:
        text = (common_dir / "config").read_text(encoding="utf-8", errors="replace")
    except OSError:
        return os.name != "nt"
    return "filemode=false" not in "".join(text.lower().split())


def _is_ignored(rel_path: str, *, is_dir: bool, rules: list[_IgnoreRule]) -> bool:
    ignored = False
    for rule in rules:
        if rule.matches(rel_path, is_dir=is_dir):
            ignored = not rule.negated
    return ignored


def find_untracked_files(  # noqa: C901
    work_tree: Path,
    common_dir: Path,
    tracked_paths: set[str],
    submodule_dirs: set[str],
) -> list[str]:
    """Walk work_tree and list untracked files respecting all ignore files and submodules."""
    base_rules = _load_ignore_rules(_global_excludes_path(common_dir), "")
    base_rules.extend(_load_ignore_rules(common_dir / "info" / "exclude", ""))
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
            if rel_dir in submodule_dirs:
                continue
            if _is_ignored(rel_dir, is_dir=True, rules=local_rules):
                continue
            kept_dirs.append(dirname)
        dirs[:] = kept_dirs

        for filename in sorted(files):
            if filename == ".git":
                continue
            rel_file = f"{prefix}{filename}"
            if rel_file in tracked_paths:
                continue
            if _is_ignored(rel_file, is_dir=False, rules=local_rules):
                continue
            untracked.append(rel_file)
    return untracked

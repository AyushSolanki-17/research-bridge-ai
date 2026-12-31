import os
import subprocess
import sys
import time
import tracemalloc
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from research_bridge._git import read_git_info


def _git(repo: Path, *args: str) -> str:
    result = subprocess.run(  # noqa: S603
        ["git", *args],  # noqa: S607
        cwd=repo,
        check=True,
        capture_output=True,
        text=True,
    )
    return result.stdout.strip()


def _init_repo(tmp_path: Path) -> Path:
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init")
    _git(repo, "config", "user.email", "test@example.com")
    _git(repo, "config", "user.name", "Test User")
    (repo / "a.txt").write_text("hello\n", encoding="utf-8")
    (repo / "dir").mkdir()
    (repo / "dir" / "b.txt").write_text("world\n", encoding="utf-8")
    (repo / ".gitignore").write_text("*.log\nbuild/\n", encoding="utf-8")
    _git(repo, "add", ".")
    _git(repo, "commit", "-m", "initial")
    return repo


def test_clean_repo_and_touched_file_are_clean(tmp_path):
    repo = _init_repo(tmp_path)
    head = _git(repo, "rev-parse", "HEAD")

    commit, dirty, changed = read_git_info(repo)
    assert commit == head
    assert dirty is False
    assert changed == []

    # Touching a file without changing its content stays clean.
    target = repo / "a.txt"
    future = time.time() + 10
    os.utime(target, (future, future))
    commit, dirty, changed = read_git_info(repo)
    assert commit == head
    assert dirty is False
    assert changed == []


def test_untracked_file_is_detected_and_gitignore_is_respected(tmp_path):
    repo = _init_repo(tmp_path)
    (repo / "ignored.log").write_text("noise\n", encoding="utf-8")
    (repo / "build").mkdir()
    (repo / "build" / "out.bin").write_bytes(b"\x00\x01")

    _, dirty, changed = read_git_info(repo)
    assert dirty is False
    assert changed == []

    (repo / "new_script.py").write_text("print('hi')\n", encoding="utf-8")
    _, dirty, changed = read_git_info(repo)
    assert dirty is True
    assert changed == ["new_script.py"]


def test_staged_but_uncommitted_change_is_detected(tmp_path):
    repo = _init_repo(tmp_path)
    (repo / "staged_new.py").write_text("x = 1\n", encoding="utf-8")
    _git(repo, "add", "staged_new.py")

    _, dirty, changed = read_git_info(repo)
    assert dirty is True
    assert "staged_new.py" in changed

    _git(repo, "commit", "-m", "add staged_new")
    (repo / "a.txt").write_text("edited\n", encoding="utf-8")
    _git(repo, "add", "a.txt")

    _, dirty, changed = read_git_info(repo)
    assert dirty is True
    assert "a.txt" in changed


def test_git_index_version_4_detects_clean_modified_staged_and_untracked(tmp_path):
    repo = _init_repo(tmp_path)
    _git(repo, "update-index", "--index-version", "4")
    (repo / "dir" / "c.txt").write_text("third\n", encoding="utf-8")
    _git(repo, "add", "dir/c.txt")
    _git(repo, "commit", "-m", "add c")

    # Clean v4 index.
    _, dirty, changed = read_git_info(repo)
    assert dirty is False
    assert changed == []

    # Modified tracked file under v4 index (prefix-compressed path).
    (repo / "dir" / "c.txt").write_text("modified\n", encoding="utf-8")
    _, dirty, changed = read_git_info(repo)
    assert dirty is True
    assert "dir/c.txt" in changed

    # Staged under v4 index.
    _git(repo, "add", "dir/c.txt")
    _, dirty, changed = read_git_info(repo)
    assert dirty is True
    assert "dir/c.txt" in changed


def _porcelain_paths(repo: Path) -> set[str]:
    output = _git(repo, "status", "--porcelain", "-uall")
    paths: set[str] = set()
    for line in output.splitlines():
        if len(line) < 4:
            continue
        entry = line[3:]
        if " -> " in entry:
            entry = entry.split(" -> ", 1)[1]
        paths.add(entry)
    return paths


def test_packed_objects_after_git_gc_detect_staged_edit_and_delete(tmp_path):
    repo = _init_repo(tmp_path)
    # Create multiple commits so git gc writes packfiles with deltas.
    for i in range(6):
        (repo / "a.txt").write_text(f"line {i}\n" + ("same content\n" * 20), encoding="utf-8")
        _git(repo, "add", "a.txt")
        _git(repo, "commit", "-m", f"edit {i}")
    _git(repo, "gc", "--aggressive")

    # Clean packed repo matches git status --porcelain.
    _, dirty, changed = read_git_info(repo)
    assert dirty is False
    assert set(changed) == _porcelain_paths(repo)

    # Staged edit in packed repo.
    (repo / "a.txt").write_text("staged edit after gc\n", encoding="utf-8")
    _git(repo, "add", "a.txt")
    _, dirty, changed = read_git_info(repo)
    assert dirty is True
    assert set(changed) == _porcelain_paths(repo)

    # Staged delete in packed repo.
    _git(repo, "rm", "dir/b.txt")
    _, dirty, changed = read_git_info(repo)
    assert dirty is True
    assert set(changed) == _porcelain_paths(repo)


def test_linked_worktree_from_subfolder_matches_git_status(tmp_path):
    repo = _init_repo(tmp_path)
    (repo / "src").mkdir()
    (repo / "src" / "main.py").write_text("print(1)\n", encoding="utf-8")
    _git(repo, "add", ".")
    _git(repo, "commit", "-m", "add src")

    wt = tmp_path / "linked-wt"
    _git(repo, "worktree", "add", str(wt), "-b", "feature")

    # Calling read_git_info from inside src/ of a clean linked worktree stays clean.
    _, dirty, changed = read_git_info(wt / "src")
    assert dirty is False
    assert changed == []
    assert set(changed) == _porcelain_paths(wt)

    # Adding an untracked file in the linked worktree is detected from src/.
    (wt / "extra.py").write_text("x = 2\n", encoding="utf-8")
    _, dirty, changed = read_git_info(wt / "src")
    assert dirty is True
    assert set(changed) == _porcelain_paths(wt)


def test_clean_repository_with_submodule_reports_clean(tmp_path):
    sub = tmp_path / "sub"
    sub.mkdir()
    _git(sub, "init")
    _git(sub, "config", "user.email", "test@example.com")
    _git(sub, "config", "user.name", "Test User")
    (sub / "a.py").write_text("val = 1\n", encoding="utf-8")
    _git(sub, "add", ".")
    _git(sub, "commit", "-m", "sub init")

    parent = _init_repo(tmp_path)
    _git(parent, "-c", "protocol.file.allow=always", "submodule", "add", str(sub), "sm")
    _git(parent, "commit", "-m", "add submodule")

    _, dirty, changed = read_git_info(parent)
    assert dirty is False
    assert changed == []
    assert set(changed) == _porcelain_paths(parent)


def test_gitignore_double_star_escape_and_single_star_slash(tmp_path):
    repo = _init_repo(tmp_path)
    (repo / ".gitignore").write_text(
        "**/*.ckpt\nlogs/**/*.txt\n\\#x\ndocs/*.md\n",
        encoding="utf-8",
    )
    _git(repo, "add", ".gitignore")
    _git(repo, "commit", "-m", "update gitignore")

    # Ignored files: model.ckpt, logs/a.txt, #x, docs/top.md.
    (repo / "model.ckpt").write_text("weights", encoding="utf-8")
    (repo / "logs").mkdir()
    (repo / "logs" / "a.txt").write_text("log", encoding="utf-8")
    (repo / "#x").write_text("hash file", encoding="utf-8")
    (repo / "docs" / "deep").mkdir(parents=True)
    (repo / "docs" / "top.md").write_text("top", encoding="utf-8")

    _, dirty, changed = read_git_info(repo)
    assert dirty is False
    assert set(changed) == _porcelain_paths(repo)

    # docs/deep/x.md must NOT be ignored by docs/*.md.
    (repo / "docs" / "deep" / "x.md").write_text("deep", encoding="utf-8")
    _, dirty, changed = read_git_info(repo)
    assert dirty is True
    assert changed == ["docs/deep/x.md"]
    assert set(changed) == _porcelain_paths(repo)


def test_global_excludes_file_is_respected(tmp_path, monkeypatch):
    global_ignore = tmp_path / "global_ignore"
    global_ignore.write_text(".DS_Store\n", encoding="utf-8")
    repo = _init_repo(tmp_path)
    _git(repo, "config", "core.excludesFile", str(global_ignore))

    (repo / ".DS_Store").write_bytes(b"\x00\x01")
    _, dirty, changed = read_git_info(repo)
    assert dirty is False
    assert set(changed) == _porcelain_paths(repo)


def test_a_large_packed_history_is_not_loaded_into_memory(tmp_path):
    repo = _init_repo(tmp_path)
    (repo / "weights.bin").write_bytes(os.urandom(20 * 1024 * 1024))
    _git(repo, "add", "-A")
    _git(repo, "commit", "-m", "weights")
    _git(repo, "gc")

    tracemalloc.start()
    _, dirty, _changed = read_git_info(repo)
    _size, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()

    assert dirty is False
    assert peak < 5 * 1024 * 1024


@pytest.mark.parametrize("pattern", ["*.idx", "*.pack"])
def test_a_damaged_pack_is_reported_as_unknown_and_never_raises(tmp_path, pattern):
    repo = _init_repo(tmp_path)
    _git(repo, "gc")
    for path in (repo / ".git" / "objects" / "pack").glob(pattern):
        path.chmod(0o644)
        path.write_bytes(path.read_bytes()[:30])

    _, dirty, _changed = read_git_info(repo)

    assert dirty is True


@pytest.mark.parametrize("staged", [False, True])
def test_a_changed_file_permission_is_found(tmp_path, staged):
    repo = _init_repo(tmp_path)
    name = "tracked.txt"
    (repo / name).write_text("x\n", encoding="utf-8")
    _git(repo, "add", name)
    _git(repo, "commit", "-m", "tracked")
    (repo / name).chmod(0o755)
    if staged:
        _git(repo, "add", name)

    _, dirty, changed = read_git_info(repo)

    assert (dirty, changed) == (True, [name])

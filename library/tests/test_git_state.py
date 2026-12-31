import os
import subprocess
import sys
import time
from pathlib import Path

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

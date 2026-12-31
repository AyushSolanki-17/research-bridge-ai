import asyncio
import subprocess
import sys
import time

from research_bridge_server.paper_search.cache import FileCache


async def test_answers_survive_a_restart_and_expire(tmp_path, monkeypatch):
    path = str(tmp_path / "cache.db")
    first = FileCache(path)
    await first.put("a", {"title": "Ünï"})

    second = FileCache(path)
    assert await second.get("a") == {"title": "Ünï"}
    assert await second.get("b") is None
    later = time.time() + 8 * 24 * 60 * 60
    monkeypatch.setattr(time, "time", lambda: later)
    assert await second.get("a") is None


async def test_many_answers_can_be_saved_at_once(tmp_path):
    cache = FileCache(str(tmp_path / "cache.db"))
    await asyncio.gather(*(cache.put(f"key {n}", {"n": n}) for n in range(40)))
    found = await asyncio.gather(*(cache.get(f"key {n}") for n in range(40)))
    assert found == [{"n": n} for n in range(40)]


def test_the_paper_library_needs_only_httpx():
    """Somebody who uses it in their own project installs neither a server nor a database."""
    code = (
        "import sys\n"
        "for name in ('fastapi', 'starlette', 'sqlalchemy', 'psycopg', 'pydantic', 'mcp'):\n"
        "    sys.modules[name] = None\n"
        "import research_bridge_server.paper_search.cache\n"
        "import research_bridge_server.paper_search.citation_map\n"
    )
    command = [sys.executable, "-c", code]
    result = subprocess.run(command, capture_output=True, text=True)  # noqa: S603
    assert result.returncode == 0, result.stderr

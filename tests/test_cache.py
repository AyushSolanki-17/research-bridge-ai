import time

from research_bridge_server.paper_search.cache_repository import FileCache


async def test_answers_survive_a_restart_and_expire(tmp_path, monkeypatch):
    path = str(tmp_path / "cache.db")
    first = FileCache(path)
    await first.put("a", {"title": "Ünï"})
    first.close()

    second = FileCache(path)
    assert await second.get("a") == {"title": "Ünï"}
    assert await second.get("b") is None
    later = time.time() + 8 * 24 * 60 * 60
    monkeypatch.setattr(time, "time", lambda: later)
    assert await second.get("a") is None
    second.close()

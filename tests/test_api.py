from fastapi.testclient import TestClient

from research_bridge_server.paper_search.router import app


def test_routes_reject_bad_input_and_only_serve_files_from_the_web_folder(tmp_path, monkeypatch):
    web = tmp_path / "web"
    web.mkdir()
    (web / "index.html").write_text("the web app")
    (tmp_path / "secret.txt").write_text("secret")
    monkeypatch.setenv("CACHE_FILE", str(tmp_path / "cache.db"))
    with TestClient(app) as client:
        assert client.get("/api/papers/abc").status_code == 422
        assert client.get("/api/search?q=a").status_code == 422
        for bad_id in ("W" + "1" * 500, "W%D9%A1%D9%A2"):
            assert client.get(f"/api/papers/{bad_id}/map").status_code == 422
        for bad in ("steps=0", "steps=4", "limit=1", "limit=201", "direction=up"):
            assert client.get(f"/api/papers/W1/map?{bad}").status_code == 422
        assert client.get("/").status_code == 404
        monkeypatch.setenv("WEB_DIR", str(web))
        assert client.get("/papers/W1").text == "the web app"
        assert client.get("/%2e%2e/secret.txt").text == "the web app"
        assert client.get("/api/nothing").status_code == 404

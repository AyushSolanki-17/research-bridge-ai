from datetime import timedelta

import pytest
from work import Work

from research_bridge_server.core.config import AppMode
from research_bridge_server.files.store import FileStore


@pytest.fixture
def work(client) -> Work:
    return Work(client)


@pytest.fixture
def store(app, tmp_path) -> FileStore:
    file_store = FileStore(tmp_path / "files")
    app.state.file_store = file_store
    return file_store


def test_view_token_serves_strict_sandbox_headers_and_expires_after_5_minutes(
    work, client, clock, store
):
    html = "<script>fetch('/api/projects'); document.cookie;</script><h1>Hi</h1>"
    art = client.post(
        f"{work.path}/artifacts",
        json={"name": "Report", "kind": "report", "content_type": "text/html", "content": html},
    ).json()

    resp = client.post(f"/api/artifacts/{art['id']}/versions/1/view")
    assert resp.status_code == 200
    body = resp.json()
    assert body["download_only"] is False
    assert body["expires_in_seconds"] == 300
    token = body["address"].rsplit("/", 1)[-1]

    viewed = client.get(f"/view/{token}")
    assert viewed.status_code == 200
    assert 'srcdoc="&lt;script&gt;fetch(' in viewed.text
    csp = viewed.headers["content-security-policy"]
    assert "sandbox;" in csp
    assert "allow-scripts" not in csp
    assert "script-src 'none'" in csp
    assert "default-src 'none'" in csp
    assert "connect-src 'none'" in csp
    assert "form-action 'none'" in csp
    assert "frame-ancestors" in csp
    assert 'sandbox=""' in viewed.text
    assert viewed.headers["x-content-type-options"] == "nosniff"
    assert viewed.headers["referrer-policy"] == "no-referrer"
    assert "set-cookie" not in viewed.headers

    # After 5 minutes + 1 second the token stops working.
    clock.now += timedelta(minutes=5, seconds=1)
    assert client.get(f"/view/{token}").status_code == 404
    assert client.get("/view/not-a-real-token").status_code == 404


def test_markdown_sent_as_plain_text_and_svg_sandboxed(work, client, store):
    md = client.post(
        f"{work.path}/artifacts",
        json={"name": "Notes", "kind": "spec", "content_type": "text/markdown", "content": "# Hi"},
    ).json()
    md_token = (
        client.post(f"/api/artifacts/{md['id']}/versions/1/view")
        .json()["address"]
        .rsplit("/", 1)[1]
    )
    md_resp = client.get(f"/view/{md_token}")
    assert md_resp.headers["content-type"].startswith("text/plain")

    svg = client.post(
        f"{work.path}/artifacts",
        json={
            "name": "Diagram",
            "kind": "diagram",
            "content_type": "image/svg+xml",
            "content": "<svg xmlns='http://www.w3.org/2000/svg'></svg>",
        },
    ).json()
    svg_token = (
        client.post(f"/api/artifacts/{svg['id']}/versions/1/view")
        .json()["address"]
        .rsplit("/", 1)[1]
    )
    svg_resp = client.get(f"/view/{svg_token}")
    assert svg_resp.status_code == 200
    assert "script-src 'none'" in svg_resp.headers["content-security-policy"]
    assert 'sandbox=""' in svg_resp.text


def test_server_mode_without_artifacts_url_is_download_only(work, client, app, store):
    art = client.post(
        f"{work.path}/artifacts",
        json={"name": "Page", "kind": "report", "content_type": "text/html", "content": "<p>x</p>"},
    ).json()
    app.state.mode = AppMode.SERVER
    app.state.artifacts_url = None
    resp = client.post(f"/api/artifacts/{art['id']}/versions/1/view").json()
    assert resp["download_only"] is True
    assert resp["address"] is None
    assert "ARTIFACTS_URL" in resp["reason"]

    app.state.artifacts_url = "https://artifacts.example.org"
    with_url = client.post(f"/api/artifacts/{art['id']}/versions/1/view").json()
    assert with_url["download_only"] is False
    assert with_url["address"].startswith("https://artifacts.example.org/view/")


def test_another_organization_cannot_create_view_link(work, client, stranger, store):
    art = client.post(
        f"{work.path}/artifacts",
        json={"name": "Private", "kind": "report", "content": "secret"},
    ).json()
    assert stranger.post(f"/api/artifacts/{art['id']}/versions/1/view").status_code == 404


def test_server_mode_refuses_artifacts_url_equal_to_public_url():
    from research_bridge_server.core.config import SettingsInvalid, read_settings

    with pytest.raises(SettingsInvalid):
        read_settings(
            {
                "APP_MODE": "server",
                "DATABASE_URL": "postgresql://u:p@127.0.0.1:5433/db",
                "PUBLIC_URL": "https://lab.example.org",
                "ARTIFACTS_URL": "https://lab.example.org",
            }
        )


def test_server_mode_allows_view_on_artifacts_host(product_database, tmp_path):
    from conftest import PeopleOfTheTest
    from fastapi.testclient import TestClient

    from research_bridge_server.app import create_app

    server_app = create_app(
        {
            "APP_MODE": "server",
            "DATABASE_URL": product_database.render_as_string(hide_password=False),
            "PUBLIC_URL": "https://lab.example.org",
            "ARTIFACTS_URL": "https://artifacts.example.org",
        },
        accounts=PeopleOfTheTest(),
    )
    server_app.state.file_store = FileStore(tmp_path / "srv_files")
    app_client = TestClient(server_app, base_url="https://lab.example.org")
    proj = app_client.post(
        "/api/projects",
        json={"name": "P", "short_name": "SRV", "goal": "g", "kind": "engineering"},
    ).json()
    art = app_client.post(
        f"/api/projects/{proj['id']}/artifacts",
        json={
            "name": "Page",
            "kind": "report",
            "content_type": "text/html",
            "content": "<p>ok</p>",
        },
    ).json()
    view = app_client.post(f"/api/artifacts/{art['id']}/versions/1/view").json()
    token = view["address"].rsplit("/", 1)[-1]

    art_client = TestClient(server_app, base_url="https://artifacts.example.org")
    resp = art_client.get(f"/view/{token}")
    assert resp.status_code == 200
    assert 'srcdoc="&lt;p&gt;ok&lt;/p&gt;"' in resp.text
    assert "frame-ancestors https://lab.example.org" in resp.headers["content-security-policy"]
    # Non-/view paths remain blocked on the artifacts host.
    assert art_client.get("/api/projects").status_code == 403


def test_a_page_sits_in_an_inner_frame_so_it_cannot_walk_to_another_site(work, client, store):
    html = '<script>location="https://example.org/?q=1"</script>'
    art = client.post(
        f"{work.path}/artifacts",
        json={"name": "Walk", "kind": "report", "content_type": "text/html", "content": html},
    ).json()
    address = client.post(f"/api/artifacts/{art['id']}/versions/1/view").json()["address"]

    viewed = client.get(f"/view/{address.rsplit('/', 1)[1]}")

    assert '<iframe sandbox="" srcdoc="&lt;script&gt;location=' in viewed.text
    assert "<script>" not in viewed.text
    assert "default-src 'none'" in viewed.headers["content-security-policy"]


def test_server_mode_refuses_artifacts_on_the_apps_host_with_another_port():
    from research_bridge_server.core.config import SettingsInvalid, read_settings

    with pytest.raises(SettingsInvalid):
        read_settings(
            {
                "APP_MODE": "server",
                "DATABASE_URL": "postgresql://u:p@127.0.0.1:5433/db",
                "PUBLIC_URL": "https://lab.example.org",
                "ARTIFACTS_URL": "https://lab.example.org:8443",
            }
        )

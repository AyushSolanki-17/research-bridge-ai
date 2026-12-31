"""Tests for GET /api/reachable and connection_check.py."""

import ssl

import httpx
from fastapi.testclient import TestClient

from research_bridge_server.core.connection_check import ConnectionStatus, check_connection


def _client_with_handler(handler) -> httpx.Client:
    return httpx.Client(transport=httpx.MockTransport(handler))


def test_reachable_returns_only_name_version_and_needs_sign_in(client: TestClient):
    response = client.get("/api/reachable")

    assert response.status_code == 200
    body = response.json()
    assert set(body.keys()) == {"name", "version", "needs_sign_in"}
    assert body["name"] == "Research Bridge"
    assert isinstance(body["version"], str)
    assert body["needs_sign_in"] is False


def test_reachable_is_open_and_reports_sign_in_in_server_mode(product_database):
    from local_database import full_text

    from research_bridge_server.app import create_app

    app = create_app(
        {
            "APP_MODE": "server",
            "PUBLIC_URL": "https://lab.example.org",
            "DATABASE_URL": full_text(product_database),
        }
    )
    anon = TestClient(app, base_url="https://lab.example.org", client=("203.0.113.10", 1))
    response = anon.get("/api/reachable")
    app.state.engine.dispose()

    assert response.status_code == 200
    assert set(response.json().keys()) == {"name", "version", "needs_sign_in"}
    assert response.json()["needs_sign_in"] is True


def test_check_connection_all_good():
    def handler(request: httpx.Request) -> httpx.Response:
        assert str(request.url) == "https://lab.example.org/api/reachable"
        return httpx.Response(
            200,
            json={"name": "Research Bridge", "version": "0.2.0", "needs_sign_in": True},
        )

    report = check_connection("https://lab.example.org/", client=_client_with_handler(handler))
    assert report.status == ConnectionStatus.ALL_GOOD


def test_check_connection_personal_mode():
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={"name": "Research Bridge", "version": "0.2.0", "needs_sign_in": False},
        )

    report = check_connection("https://lab.example.org", client=_client_with_handler(handler))
    assert report.status == ConnectionStatus.PERSONAL_MODE
    assert "APP_MODE=server" in report.message


def test_check_connection_wrong_host():
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            403,
            json={
                "detail": "Open Research Bridge at https://other.example.org.",
                "request_id": "1",
            },
        )

    report = check_connection("https://lab.example.org", client=_client_with_handler(handler))
    assert report.status == ConnectionStatus.WRONG_HOST
    assert "PUBLIC_URL" in report.message


def test_check_connection_wrong_certificate():
    def handler(_request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("TLS failed") from ssl.SSLCertVerificationError("bad cert")

    report = check_connection("https://lab.example.org", client=_client_with_handler(handler))
    assert report.status == ConnectionStatus.WRONG_CERTIFICATE


def test_check_connection_no_answer():
    def handler(_request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("connection refused")

    report = check_connection("https://lab.example.org", client=_client_with_handler(handler))
    assert report.status == ConnectionStatus.NO_ANSWER

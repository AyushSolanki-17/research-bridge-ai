"""Server mode authentication: setup, sign-in, cookies, limits, passwords and resets."""

from datetime import timedelta
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from local_database import LOCAL_SERVER, full_text, run_sql
from sqlalchemy import text

from research_bridge_server.accounts.auth import SESSION_COOKIE
from research_bridge_server.accounts.person import Person
from research_bridge_server.accounts.service import AccountsService, ensure_setup_code
from research_bridge_server.api import create_app
from research_bridge_server.database.connection import open_engine, transaction
from research_bridge_server.database.upgrade import upgrade_database
from research_bridge_server.dependencies import current_time

PUBLIC_URL = "https://lab.example.org"
PASSWORD = "a long plain password"  # noqa: S105
NEW_PASSWORD = "another plain password"  # noqa: S105


@pytest.fixture
def server_db():
    """An isolated database per test so setup and login limits never collide."""
    address = LOCAL_SERVER.set(database=f"test-{uuid4().hex}")
    upgrade_database(address)
    yield address
    run_sql(LOCAL_SERVER, f'DROP DATABASE "{address.database}" WITH (FORCE)')


@pytest.fixture
def server_env(server_db):
    return {
        "APP_MODE": "server",
        "PUBLIC_URL": PUBLIC_URL,
        "DATABASE_URL": full_text(server_db),
    }


@pytest.fixture
def setup_code(server_db) -> str:
    engine = open_engine(server_db)
    try:
        with transaction(engine) as connection:
            code = ensure_setup_code(connection)
            assert code is not None
            return code
    finally:
        engine.dispose()


@pytest.fixture
def server_app(server_env, clock):
    app = create_app(server_env)
    app.dependency_overrides[current_time] = lambda: clock.now
    yield app
    app.state.engine.dispose()


@pytest.fixture
def anon(server_app) -> TestClient:
    return TestClient(server_app, base_url=PUBLIC_URL, client=("203.0.113.10", 50000))


def _assert_error(response, status: int, detail: str | None = None) -> None:
    assert response.status_code == status, response.text
    body = response.json()
    assert "detail" in body
    assert body["request_id"] == response.headers["X-Request-ID"]
    if detail:
        assert detail in body["detail"]


def _setup_owner(client: TestClient, code: str, email: str = "ada@lab.example"):
    return client.post(
        "/api/setup",
        json={"name": "Ada", "email": email, "password": PASSWORD, "setup_code": code},
    )


def test_every_protected_route_requires_a_session_in_server_mode(anon, setup_code):
    _setup_owner(anon, setup_code)
    anon.cookies.clear()

    protected = [
        ("GET", "/api/health"),
        ("GET", "/api/home"),
        ("GET", "/api/projects"),
        ("POST", "/api/projects"),
        ("GET", "/api/search?q=transformers"),
        ("GET", "/api/papers/W123456"),
        ("GET", "/api/me/sessions"),
        ("DELETE", "/api/me/sessions"),
        ("POST", "/api/me/password"),
    ]
    for method, path in protected:
        response = anon.request(method, path)
        _assert_error(response, 401, "Sign in")


def test_setup_works_once_and_rejects_wrong_code(anon, setup_code):
    assert anon.get("/api/session").json() == {
        "mode": "server",
        "person": None,
        "needs_setup": True,
    }

    _assert_error(_setup_owner(anon, "wrong-code"), 403, "setup code")

    first = _setup_owner(anon, setup_code)
    assert first.status_code == 201
    assert first.json()["needs_setup"] is False
    assert first.json()["person"]["name"] == "Ada"
    assert first.json()["person"]["role"] == "owner"

    set_cookie = first.headers["set-cookie"].lower()
    assert "httponly" in set_cookie
    assert "samesite=lax" in set_cookie
    assert "secure" in set_cookie

    _assert_error(_setup_owner(anon, setup_code), 409, "already been completed")


def test_only_sha256_of_session_token_is_stored(anon, setup_code, server_app):
    response = _setup_owner(anon, setup_code)
    raw_token = response.cookies[SESSION_COOKIE]

    with transaction(server_app.state.engine) as connection:
        stored = connection.execute(text("SELECT token_hash FROM sessions")).scalar_one()

    assert stored != raw_token
    assert len(stored) == 64


def test_stolen_old_cookie_stops_working_after_sign_out(anon, setup_code):
    _setup_owner(anon, setup_code)
    stolen = anon.cookies[SESSION_COOKIE]

    assert anon.get("/api/projects").status_code == 200
    assert anon.delete("/api/session").status_code == 204

    thief = TestClient(
        anon.app,
        base_url=PUBLIC_URL,
        client=("198.51.100.7", 50000),
        cookies={SESSION_COOKIE: stolen},
    )
    _assert_error(thief.get("/api/projects"), 401)


def test_foreign_origin_and_wrong_host_are_refused(anon, setup_code):
    _setup_owner(anon, setup_code)

    foreign = anon.post(
        "/api/projects",
        json={"name": "P", "short_name": "P", "goal": "G", "kind": "both"},
        headers={"Origin": "https://evil.example"},
    )
    _assert_error(foreign, 403, "Another website")

    wrong_host = anon.get("/api/projects", headers={"Host": "evil.example"})
    _assert_error(wrong_host, 403, PUBLIC_URL)


def test_wrong_email_and_wrong_password_get_the_same_answer(anon, setup_code):
    _setup_owner(anon, setup_code)
    anon.cookies.clear()

    wrong_email = anon.post(
        "/api/session", json={"email": "nobody@lab.example", "password": PASSWORD}
    )
    wrong_pass = anon.post(
        "/api/session", json={"email": "ada@lab.example", "password": "wrong password 123"}
    )

    _assert_error(wrong_email, 401)
    _assert_error(wrong_pass, 401)
    assert wrong_email.json()["detail"] == wrong_pass.json()["detail"]


def test_sign_in_rate_limits_by_ip_and_by_account(server_app, setup_code, clock):
    setup_client = TestClient(server_app, base_url=PUBLIC_URL, client=("203.0.113.1", 1))
    _setup_owner(setup_client, setup_code)

    # 7 failures for the same IP across different emails -> 429
    ip_client = TestClient(server_app, base_url=PUBLIC_URL, client=("198.51.100.55", 1))
    for i in range(7):
        r = ip_client.post("/api/session", json={"email": f"u{i}@lab.example", "password": "bad"})
        assert r.status_code == 401
    limited_ip = ip_client.post(
        "/api/session", json={"email": "ada@lab.example", "password": PASSWORD}
    )
    _assert_error(limited_ip, 429, "Too many wrong passwords")

    # 7 failures for the same account across different IPs -> 429
    for i in range(7):
        other = TestClient(server_app, base_url=PUBLIC_URL, client=(f"198.51.101.{i + 1}", 1))
        r = other.post("/api/session", json={"email": "ada@lab.example", "password": "bad"})
        assert r.status_code == 401
    fresh_ip = TestClient(server_app, base_url=PUBLIC_URL, client=("198.51.102.1", 1))
    limited_account = fresh_ip.post(
        "/api/session", json={"email": "ada@lab.example", "password": PASSWORD}
    )
    _assert_error(limited_account, 429, "Too many wrong passwords")

    # After 15 minutes the window clears.
    clock.now += timedelta(minutes=16)
    ok = fresh_ip.post("/api/session", json={"email": "ada@lab.example", "password": PASSWORD})
    assert ok.status_code == 200


def test_password_change_ends_all_other_sessions_and_keeps_current(server_app, setup_code):
    first = TestClient(server_app, base_url=PUBLIC_URL, client=("203.0.113.1", 1))
    _setup_owner(first, setup_code)

    second = TestClient(server_app, base_url=PUBLIC_URL, client=("203.0.113.2", 1))
    assert (
        second.post(
            "/api/session", json={"email": "ada@lab.example", "password": PASSWORD}
        ).status_code
        == 200
    )

    sessions = first.get("/api/me/sessions").json()
    assert len(sessions) == 2

    short = first.post("/api/me/password", json={"old": PASSWORD, "new": "too short"})
    _assert_error(short, 422, "at least 12")

    changed = first.post("/api/me/password", json={"old": PASSWORD, "new": NEW_PASSWORD})
    assert changed.status_code == 204

    assert first.get("/api/projects").status_code == 200
    _assert_error(second.get("/api/projects"), 401)


def test_delete_me_sessions_ends_other_sessions(server_app, setup_code):
    first = TestClient(server_app, base_url=PUBLIC_URL, client=("203.0.113.1", 1))
    _setup_owner(first, setup_code)
    second = TestClient(server_app, base_url=PUBLIC_URL, client=("203.0.113.2", 1))
    second.post("/api/session", json={"email": "ada@lab.example", "password": PASSWORD})

    removed = first.delete("/api/me/sessions")
    assert removed.status_code == 200
    assert removed.json() == {"removed": 1}
    assert first.get("/api/projects").status_code == 200
    _assert_error(second.get("/api/projects"), 401)


def test_session_expires_after_idle_and_absolute_limits(anon, setup_code, clock):
    _setup_owner(anon, setup_code)
    clock.pass_days(6)
    assert anon.get("/api/projects").status_code == 200

    # Idle for 7 days ends the session.
    clock.pass_days(7)
    _assert_error(anon.get("/api/projects"), 401)

    # Active use keeps it alive up to 30 days total, then it ends.
    assert (
        anon.post(
            "/api/session", json={"email": "ada@lab.example", "password": PASSWORD}
        ).status_code
        == 200
    )
    for _ in range(5):
        clock.pass_days(5)
        assert anon.get("/api/projects").status_code == 200
    clock.pass_days(5)
    _assert_error(anon.get("/api/projects"), 401)


def test_password_reset_link_works_once_for_30_minutes_and_ends_sessions(
    anon, setup_code, server_app, clock
):
    _setup_owner(anon, setup_code)
    with transaction(server_app.state.engine) as connection:
        expired_token = AccountsService(connection, clock.now).create_password_reset(
            "ada@lab.example"
        )

    clock.now += timedelta(minutes=31)
    _assert_error(
        anon.post("/api/password-reset", json={"token": expired_token, "password": NEW_PASSWORD}),
        409,
        "expired",
    )

    with transaction(server_app.state.engine) as connection:
        valid_token = AccountsService(connection, clock.now).create_password_reset(
            "ada@lab.example"
        )

    assert (
        anon.post(
            "/api/password-reset", json={"token": valid_token, "password": NEW_PASSWORD}
        ).status_code
        == 204
    )
    _assert_error(
        anon.post("/api/password-reset", json={"token": valid_token, "password": PASSWORD}),
        409,
        "invalid",
    )
    # Existing session ended.
    _assert_error(anon.get("/api/projects"), 401)
    # New password works.
    assert (
        anon.post(
            "/api/session", json={"email": "ada@lab.example", "password": NEW_PASSWORD}
        ).status_code
        == 200
    )


def test_custom_accounts_implementation_can_be_injected(server_db):
    class FixedAccounts:
        mode = "custom"

        def identify(self, request, connection):
            del request, connection
            return Person(id="ext-1", organization_id="ext-org", name="External", role="member")

    app = create_app(
        {"APP_MODE": "personal", "DATABASE_URL": full_text(server_db)},
        accounts=FixedAccounts(),
    )
    client = TestClient(app, base_url="http://127.0.0.1:8000", client=("127.0.0.1", 1))
    assert client.get("/api/session").json() == {
        "mode": "custom",
        "person": {"id": "ext-1", "name": "External", "role": "member"},
        "needs_setup": False,
    }
    app.state.engine.dispose()


def test_localhost_server_mode_cookie_is_not_secure(server_db, setup_code):
    app = create_app(
        {
            "APP_MODE": "server",
            "PUBLIC_URL": "http://localhost:8000",
            "DATABASE_URL": full_text(server_db),
        }
    )
    client = TestClient(app, base_url="http://localhost:8000", client=("127.0.0.1", 1))
    response = _setup_owner(client, setup_code)
    assert response.status_code == 201
    assert "secure" not in response.headers["set-cookie"].lower()
    app.state.engine.dispose()

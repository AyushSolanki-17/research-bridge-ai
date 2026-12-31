"""Server mode under pressure: requests at the same moment, leftover links and open addresses."""

import logging
import logging.config
import sys
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import httpx
import pytest
import uvicorn
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from test_accounts import (  # noqa: F401
    NEW_PASSWORD,
    PASSWORD,
    PUBLIC_URL,
    _setup_owner,
    anon,
    server_app,
    server_db,
    server_env,
    setup_code,
)
from test_people import _invite_and_accept

from research_bridge_server.__main__ import main
from research_bridge_server.app import create_app
from research_bridge_server.authentication import service as service_module
from research_bridge_server.authentication.service import AuthenticationService, ensure_setup_code
from research_bridge_server.core.config import read_settings
from research_bridge_server.core.connection_check import ConnectionStatus, check_connection
from research_bridge_server.database.engine import transaction
from research_bridge_server.database.tables.authentication import login_failures_table


def _client(app, number: int = 1) -> TestClient:
    return TestClient(app, base_url=PUBLIC_URL, client=(f"203.0.113.{number}", 1))


def _at_once(calls):
    start = Barrier(len(calls))

    def run(call):
        start.wait()
        return call().status_code

    with ThreadPoolExecutor(len(calls)) as pool:
        return sorted(pool.map(run, calls))


@pytest.fixture
def owner(server_app, setup_code) -> TestClient:  # noqa: F811
    client = _client(server_app)
    assert _setup_owner(client, setup_code).status_code == 201
    return client


def test_guesses_sent_together_still_stop_at_seven(server_app, owner):  # noqa: F811
    guess = {"email": "ada@lab.example", "password": "a wrong password"}
    calls = [lambda n=n: _client(server_app, n).post("/api/session", json=guess) for n in range(24)]
    assert _at_once(calls) == [401] * 7 + [429] * 17


def _sign_in(app, email: str, password: str, number: int = 5) -> httpx.Response:
    body = {"email": email, "password": password}
    return _client(app, number).post("/api/session", json=body)


def test_a_slow_sign_in_does_not_hold_up_other_people(server_app, owner, clock):  # noqa: F811
    _invite_and_accept(owner, server_app, "Grace", "grace@lab.example", "member")
    with ThreadPoolExecutor(1) as pool, transaction(server_app.state.engine) as slow:
        service = AuthenticationService(slow, clock.now)
        service.sign_in(email="ada@lab.example", password=PASSWORD, client_ip="198.51.100.1")
        other = pool.submit(_sign_in, server_app, "grace@lab.example", PASSWORD)
        assert other.result(timeout=5).status_code == 200


def test_a_password_that_is_replaced_during_sign_in_does_not_work(
    server_app,  # noqa: F811
    owner,
    clock,
    monkeypatch,
):
    real = service_module.verify_password

    def reset_meanwhile(password_hash: str, password: str) -> bool:
        with transaction(server_app.state.engine) as connection:
            service = AuthenticationService(connection, clock.now)
            token = service.create_password_reset("ada@lab.example")
            service.reset_password(token=token, new_password=NEW_PASSWORD)
        return real(password_hash, password)

    monkeypatch.setattr(service_module, "verify_password", reset_meanwhile)
    assert _sign_in(server_app, "ada@lab.example", PASSWORD).status_code == 401


def test_old_failed_sign_ins_are_forgotten(server_app, owner, clock):  # noqa: F811
    for _ in range(3):
        _sign_in(server_app, "ada@lab.example", "a wrong password")
    clock.pass_days(1)
    _sign_in(server_app, "ada@lab.example", "a wrong password")

    with server_app.state.engine.connect() as connection:
        count = connection.scalar(select(func.count()).select_from(login_failures_table))
    assert count == 1


def test_a_refused_guess_does_not_tell_the_limit(server_app, owner):  # noqa: F811
    answers = [_sign_in(server_app, "ada@lab.example", "a wrong password") for _ in range(8)]
    assert answers[-1].status_code == 429
    assert "Retry-After" not in answers[-1].headers
    assert not any(sign.isdigit() for sign in answers[-1].json()["detail"])
    assert answers[-1].json()["code"] == "rate_limit"


def test_setup_sent_twice_together_makes_one_owner(server_app, setup_code):  # noqa: F811
    calls = [
        lambda n=n: _setup_owner(_client(server_app, n), setup_code, f"p{n}@lab.example")
        for n in range(4)
    ]
    assert _at_once(calls) == [201, 409, 409, 409]


def test_one_invitation_used_together_makes_one_account(server_app, owner):  # noqa: F811
    token = owner.post("/api/invitations", json={"name": "Grace", "role": "member"}).json()["token"]
    calls = [
        lambda n=n: _client(server_app, n).post(
            f"/api/invitations/open/{token}",
            json={"email": f"g{n}@lab.example", "password": PASSWORD},
        )
        for n in range(4)
    ]
    assert _at_once(calls) == [201, 409, 409, 409]


def test_two_owners_cannot_both_leave_at_once(server_app, owner):  # noqa: F811
    owner_id = owner.get("/api/people").json()[0]["id"]
    for turn in range(5):
        owner, owner_id = _demote_each_other(server_app, owner, owner_id, turn)


def _demote_each_other(app, owner, owner_id, turn):
    """Returns the one owner who is left, after removing the other."""
    other_id, other = _invite_and_accept(owner, app, "Grace", f"g{turn}@lab.example", "owner")
    member = {"role": "member"}
    statuses = _at_once(
        [
            lambda: owner.patch(f"/api/people/{other_id}", json=member),
            lambda: other.patch(f"/api/people/{owner_id}", json=member),
        ]
    )
    assert statuses.count(200) == 1, statuses
    winner, loser = (owner, other_id) if _is_owner(owner) else (other, owner_id)
    assert winner.delete(f"/api/people/{loser}").status_code == 204
    return winner, winner.get("/api/session").json()["person"]["id"]


def _is_owner(client: TestClient) -> bool:
    return client.get("/api/session").json()["person"]["role"] == "owner"


@pytest.mark.parametrize("change", ["remove", "demote"])
def test_links_made_by_someone_who_stops_being_owner_stop_working(
    server_app,  # noqa: F811
    owner,
    change,
):
    other_id, other = _invite_and_accept(owner, server_app, "Eve", "eve@lab.example", "owner")
    token = other.post("/api/invitations", json={"name": "Back", "role": "owner"}).json()["token"]

    if change == "remove":
        assert owner.delete(f"/api/people/{other_id}").status_code == 204
    else:
        answer = owner.patch(f"/api/people/{other_id}", json={"role": "member"})
        assert answer.status_code == 200

    assert _client(server_app, 9).get(f"/api/invitations/open/{token}").status_code == 409


def test_a_new_password_ends_older_reset_links(server_app, owner, clock):  # noqa: F811
    with transaction(server_app.state.engine) as connection:
        service = AuthenticationService(connection, clock.now)
        older = service.create_password_reset("ada@lab.example")
    changed = owner.post("/api/me/password", json={"old": PASSWORD, "new": NEW_PASSWORD})
    assert changed.status_code == 204

    answer = owner.post("/api/password-reset", json={"token": older, "password": PASSWORD})
    assert answer.status_code == 409


def test_secret_links_are_not_written_to_the_log(server_app, owner, caplog):  # noqa: F811
    token = owner.post("/api/invitations", json={"name": "Grace", "role": "member"}).json()["token"]
    anyone = _client(server_app, 9)
    with caplog.at_level(logging.INFO):
        anyone.get(f"/api/invitations/open/{token}")
        anyone.get(f"/invite/{token}")
        anyone.get(f"/reset-password/{token}")
    # Only our own lines: the test client writes the addresses it calls.
    ours = [r.getMessage() for r in caplog.records if r.name.startswith("research_bridge_server")]
    assert any("/api/invitations/open/" in line for line in ours)
    assert not any(token in line for line in ours)


@pytest.mark.parametrize("path", ["/docs", "/redoc", "/openapi.json"])
def test_the_api_description_is_not_open_in_server_mode(anon, path):  # noqa: F811
    assert anon.get(path).status_code == 404


def test_first_owner_keeps_the_work_done_in_personal_mode(server_env):  # noqa: F811
    personal = create_app({"APP_MODE": "personal", "DATABASE_URL": server_env["DATABASE_URL"]})
    here = TestClient(personal, base_url="http://127.0.0.1:8000", client=("127.0.0.1", 1))
    project = {"name": "Mine", "short_name": "MINE", "goal": "Solo", "kind": "both"}
    assert here.post("/api/projects", json=project).status_code == 201
    personal.state.engine.dispose()

    app = create_app(server_env)
    with transaction(app.state.engine) as connection:
        code = ensure_setup_code(connection)
    client = _client(app)
    _setup_owner(client, code)
    assert [item["name"] for item in client.get("/api/projects").json()] == ["Mine"]
    app.state.engine.dispose()


def test_invitation_link_uses_the_public_address(server_app, owner):  # noqa: F811
    # A proxy hands the request on as plain http.
    inside = TestClient(server_app, base_url="http://lab.example.org", client=("127.0.0.1", 1))
    inside.headers["Cookie"] = f"rb_session={owner.cookies['rb_session']}"
    answer = inside.post("/api/invitations", json={"name": "Linus", "role": "member"})
    assert answer.json()["link"].startswith(f"{PUBLIC_URL}/invite/")


@pytest.mark.parametrize(
    "written",
    ["https://Lab.Example.org", "https://lab.example.org:443", "HTTPS://lab.example.org/"],
)
def test_public_url_is_read_the_way_a_browser_writes_it(server_env, written):  # noqa: F811
    settings = read_settings({**server_env, "PUBLIC_URL": written})
    assert settings.public_address is not None
    assert settings.public_address.origin == PUBLIC_URL


def test_an_email_that_is_too_long_is_refused(anon, setup_code):  # noqa: F811
    answer = _setup_owner(anon, setup_code, "a" * 20000 + "@lab.example")
    assert answer.status_code == 422, answer.text


@pytest.mark.parametrize("path", ["/api/setup", "/api/session"])
def test_broken_characters_are_a_wrong_request(anon, setup_code, path):  # noqa: F811
    body = b'{"email":"a@b.example","password":"\\ud800 and twelve more"'
    if path == "/api/setup":
        body += b',"name":"Ada","setup_code":"x"'
    answer = anon.post(path, content=body + b"}", headers={"Content-Type": "application/json"})
    assert answer.status_code < 500, answer.text


def test_ended_sessions_are_not_listed(server_app, owner, clock):  # noqa: F811
    credentials = {"email": "ada@lab.example", "password": PASSWORD}
    clock.pass_days(6)
    assert _client(server_app, 2).post("/api/session", json=credentials).status_code == 200
    assert owner.get("/api/projects").status_code == 200
    clock.pass_days(6)
    assert owner.get("/api/projects").status_code == 200
    clock.pass_days(2)
    assert len(owner.get("/api/me/sessions").json()) == 1


@pytest.mark.parametrize(
    "refusal",
    [
        "Open Research Bridge at http://127.0.0.1:8000 or http://localhost:8000.",
        "Only the computer that runs Research Bridge can open it.",
    ],
)
def test_personal_mode_behind_a_tunnel_is_told_apart(refusal):
    transport = httpx.MockTransport(lambda _: httpx.Response(403, json={"detail": refusal}))
    report = check_connection(PUBLIC_URL, client=httpx.Client(transport=transport))
    assert report.status == ConnectionStatus.PERSONAL_MODE


def test_an_address_that_cannot_be_read_gets_a_message():
    report = check_connection("https://[lab")
    assert report.status == ConnectionStatus.NO_ANSWER
    assert "PUBLIC_URL" in report.message


@pytest.mark.parametrize(
    ("public_url", "listens_on"),
    [("http://localhost:8000", "127.0.0.1"), (PUBLIC_URL, "0.0.0.0")],  # noqa: S104
)
def test_plain_http_is_not_offered_to_other_computers(monkeypatch, public_url, listens_on):
    started = {}
    monkeypatch.setattr(uvicorn, "run", lambda _, **options: started.update(options))
    monkeypatch.setattr(sys, "argv", ["research_bridge_server"])
    monkeypatch.setenv("APP_MODE", "server")
    monkeypatch.setenv("PUBLIC_URL", public_url)
    monkeypatch.setenv("DATABASE_URL", "postgresql://x:y@127.0.0.1:5433/none")
    monkeypatch.setattr(logging.config, "dictConfig", lambda _: None)
    assert main() == 0
    assert started["host"] == listens_on


def test_signing_in_again_ends_the_session_the_browser_had(server_app, owner):  # noqa: F811
    old = owner.cookies["rb_session"]
    credentials = {"email": "ada@lab.example", "password": PASSWORD}
    assert owner.post("/api/session", json=credentials).status_code == 200
    assert owner.cookies["rb_session"] != old

    thief = _client(server_app, 9)
    thief.headers["Cookie"] = f"rb_session={old}"
    assert thief.get("/api/projects").status_code == 401


def test_wrong_current_passwords_are_limited_to_seven(owner):
    wrong = {"old": "a wrong password", "new": NEW_PASSWORD}
    for _ in range(7):
        assert owner.post("/api/me/password", json=wrong).status_code == 401
    right = {"old": PASSWORD, "new": NEW_PASSWORD}
    assert owner.post("/api/me/password", json=right).status_code == 429


def test_inviting_a_removed_person_brings_them_back(server_app, owner):  # noqa: F811
    person_id, _ = _invite_and_accept(owner, server_app, "Grace", "grace@lab.example", "owner")
    assert owner.delete(f"/api/people/{person_id}").status_code == 204

    back_id, back = _invite_and_accept(owner, server_app, "Grace H", "grace@lab.example")

    assert back_id == person_id
    assert back.get("/api/session").json()["person"] == {
        "id": person_id,
        "name": "Grace H",
        "role": "member",
    }
    assert len(owner.get("/api/people").json()) == 2


def test_access_changes_are_logged_without_emails_or_passwords(
    server_app,  # noqa: F811
    owner: TestClient,
    caplog: pytest.LogCaptureFixture,
):
    caplog.set_level(logging.INFO)
    _invite_and_accept(owner, server_app, "Grace", "grace@lab.example", "member")
    _sign_in(server_app, "grace@lab.example", "a wrong password")
    _sign_in(server_app, "grace@lab.example", PASSWORD)
    people = owner.get("/api/people").json()
    grace = next(one for one in people if one["name"] == "Grace")
    assert owner.patch(f"/api/people/{grace['id']}", json={"role": "owner"}).status_code == 200
    assert owner.delete(f"/api/people/{grace['id']}").status_code == 204

    lines = [record.getMessage() for record in caplog.records]
    for expected in (
        "invitation created",
        "invitation used",
        "wrong password",
        "signed in",
        "role changed",
        "person removed",
    ):
        assert expected in lines
    everything = " ".join(str(vars(record)) for record in caplog.records)
    assert "grace@lab.example" not in everything
    assert PASSWORD not in everything

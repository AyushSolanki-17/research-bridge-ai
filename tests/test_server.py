"""What every request has in common: who may enter, the request ID, errors and log lines."""

import logging

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from local_database import full_text
from pydantic import BaseModel, ConfigDict
from sqlalchemy import text

from research_bridge_server.app import create_app
from research_bridge_server.core.exceptions import ConflictError, InvalidInputError, NotFoundError
from research_bridge_server.core.log_config import RequestFormatter, current_request_id

PRIVATE = "private-word"


class Note(BaseModel):
    model_config = ConfigDict(extra="forbid")

    pages: int


@pytest.fixture
def lines(caplog) -> pytest.LogCaptureFixture:
    """Log lines as the server writes them."""
    caplog.set_level(logging.INFO)
    caplog.handler.setFormatter(RequestFormatter())
    return caplog


@pytest.fixture
def failing(app: FastAPI, client: TestClient) -> TestClient:
    """The product with extra routes that fail in every way."""
    errors = {
        "missing": NotFoundError("There is no paper 7."),
        "refused": ConflictError("Paper 7 is closed."),
        "wrong": InvalidInputError("Paper 7 has no title."),
        "crash": ValueError(PRIVATE),
    }

    @app.get("/api/fail/{name}")
    def fail(name: str) -> None:
        raise errors[name]

    @app.post("/api/notes")
    def add_note(note: Note) -> int:
        return note.pages

    @app.get("/api/sql")
    def run(statement: str) -> None:
        with app.state.engine.begin() as connection:
            connection.execute(text(statement))

    return client


def assert_error(response, status: int, detail: str) -> None:
    assert response.status_code == status
    assert detail in response.json()["detail"]
    assert response.json()["request_id"] == response.headers["X-Request-ID"]


def test_health_shows_that_the_database_answers(client):
    response = client.get("/api/health")

    assert response.json() == {"status": "ok", "database": "ok"}
    assert len(response.headers["X-Request-ID"]) == 32


def test_health_fails_when_the_database_does_not_answer():
    address = f"postgresql://user:{PRIVATE}@127.0.0.1:1/research_bridge"
    app = create_app({"APP_MODE": "personal", "DATABASE_URL": address})
    client = TestClient(app, base_url="http://localhost:8000", client=("127.0.0.1", 1))

    response = client.get("/api/health")

    assert_error(response, 503, "does not answer")
    assert PRIVATE not in response.text


@pytest.mark.parametrize("computer", ["192.168.1.20", "10.0.0.1", "2001:db8::1"])
def test_another_computer_is_refused(app, computer):
    phone = TestClient(app, base_url="http://127.0.0.1:8000", client=(computer, 1))

    assert_error(phone.get("/api/health"), 403, "Only the computer that runs")


@pytest.mark.parametrize("host", ["evil.example", "127.0.0.1.evil.example", "192.168.1.5", "["])
def test_another_host_name_is_refused(client, host):
    assert_error(client.get("/api/health", headers={"Host": host}), 403, "http://127.0.0.1:8000")


def test_host_refusal_message_uses_the_real_port(app):
    other_port = TestClient(app, base_url="http://127.0.0.1:8123", client=("127.0.0.1", 1))

    assert_error(
        other_port.get("/api/health", headers={"Host": "evil.example"}),
        403,
        "http://127.0.0.1:8123",
    )


@pytest.mark.parametrize("host", ["localhost:8000", "127.0.0.1:8000", "localhost:5174"])
def test_this_computers_names_are_accepted(client, host):
    assert client.get("/api/health", headers={"Host": host}).status_code == 200


@pytest.mark.parametrize(
    "origin", ["https://evil.example", "null", "http://127.0.0.1:3000", "https://127.0.0.1:8000"]
)
def test_a_change_from_another_website_is_refused(failing, origin):
    response = failing.post("/api/notes", json={"pages": 1}, headers={"Origin": origin})

    assert_error(response, 403, "Another website")


@pytest.mark.parametrize("headers", [{}, {"Origin": "http://127.0.0.1:8000"}])
def test_a_change_from_the_app_or_a_program_is_accepted(failing, headers):
    assert failing.post("/api/notes", json={"pages": 1}, headers=headers).json() == 1


@pytest.mark.parametrize(
    ("name", "status", "detail"),
    [
        ("missing", 404, "There is no paper 7."),
        ("refused", 409, "Paper 7 is closed."),
        ("wrong", 422, "Paper 7 has no title."),
        ("crash", 500, "Find the request ID"),
    ],
)
def test_each_error_has_its_status_and_the_request_id(failing, name, status, detail):
    assert_error(failing.get(f"/api/fail/{name}"), status, detail)


def test_an_unknown_address_is_an_error_like_the_others(client):
    assert_error(client.get("/api/nothing"), 404, "Not Found")


@pytest.mark.parametrize("body", [{"pages": PRIVATE}, {"pages": 1, PRIVATE: 1}, {}, PRIVATE])
def test_wrong_input_is_never_repeated(failing, lines, body):
    response = failing.post("/api/notes", json=body)

    assert response.status_code == 422
    assert PRIVATE not in response.text
    assert PRIVATE not in lines.text


def test_broken_json_is_wrong_input(failing):
    assert_error(
        failing.post("/api/notes", content="{", headers={"Content-Type": "application/json"}),
        422,
        "JSON",
    )


def test_a_character_that_cannot_be_saved_is_wrong_input(failing):
    response = failing.get("/api/sql", params={"statement": "SELECT 'a'::integer"})

    assert_error(response, 422, "cannot be saved")


def test_a_stopped_database_is_reported(failing):
    kill = "SELECT pg_terminate_backend(pg_backend_pid())"

    assert_error(failing.get("/api/sql", params={"statement": kill}), 503, "Nothing was saved")


def test_every_log_line_of_a_request_has_its_id(failing, lines):
    request_id = failing.get("/api/fail/crash").headers["X-Request-ID"]

    ours = [record for record in lines.records if record.name.startswith("research_bridge")]
    assert len(ours) == 2
    assert lines.text.count(f"[{request_id}] research_bridge_server") == 2
    assert "ValueError at:" in lines.text


def test_each_line_of_a_traceback_has_the_request_id(failing, lines):
    failing.get("/api/fail/crash")
    error = next(record for record in lines.records if record.levelname == "ERROR")

    token = current_request_id.set("request-7")
    written = RequestFormatter().format(error).splitlines()
    current_request_id.reset(token)

    assert len(written) > 1
    assert all("[request-7]" in line for line in written)


def test_logs_hold_no_query_and_no_private_error_text(failing, lines):
    failing.get("/api/health", params={"search": PRIVATE})
    failing.get("/api/fail/crash")
    failing.get("/api/sql", params={"statement": f"SELECT '{PRIVATE}'::integer"})

    assert "GET /api/health 200" in lines.text
    assert PRIVATE not in "".join(
        line for line in lines.text.splitlines(keepends=True) if "research_bridge_server" in line
    )


def test_a_strange_address_cannot_forge_a_log_line(client, lines):
    client.get("/api/x%0AERROR forged")

    assert "/api/x%0AERROR%20forged 404" in lines.text


def test_the_web_app_is_served_for_every_page(product_database, tmp_path):
    (tmp_path / "assets").mkdir()
    (tmp_path / "assets" / "app.js").write_text("start()")
    (tmp_path / "index.html").write_text("the app")
    settings = {"DATABASE_URL": full_text(product_database), "WEB_DIR": str(tmp_path)}
    app = create_app({"APP_MODE": "personal", **settings})
    client = TestClient(app, base_url="http://127.0.0.1:8000", client=("127.0.0.1", 1))

    assert client.get("/").text == "the app"
    assert client.get("/projects/1").text == "the app"
    assert client.get("/assets/app.js").text == "start()"
    assert client.get("/../pyproject.toml").text == "the app"
    assert_error(client.get("/api/nothing"), 404, "Not Found")
    assert_error(client.get("/assets/nothing.js"), 404, "Not Found")

from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

import pytest
from fastapi import FastAPI, Request
from fastapi.testclient import TestClient
from local_database import LOCAL_SERVER, databases_starting_with, full_text, run_sql
from sqlalchemy import URL

from research_bridge_server.app import create_app
from research_bridge_server.core.identity import Person
from research_bridge_server.database.upgrade import upgrade_database


class Clock:
    """The time in a test. It stands still until the test changes it."""

    def __init__(self) -> None:
        self.now = datetime(2026, 12, 22, 12, 0, tzinfo=UTC)

    def pass_days(self, days: int) -> None:
        self.now += timedelta(days=days)


THIS_COMPUTER = ("127.0.0.1", 50000)


@pytest.fixture(autouse=True)
def home(tmp_path_factory, monkeypatch) -> Path:
    """A temporary home folder, so that no test touches real backups or locks."""
    # Docker finds its compose command in the real one.
    monkeypatch.setenv("DOCKER_CONFIG", str(Path.home() / ".docker"))
    folder = tmp_path_factory.mktemp("home")
    monkeypatch.setenv("HOME", str(folder))
    return folder


@pytest.fixture
def address() -> Iterator[URL]:
    """The address of a database that does not exist yet. It is removed after the test."""
    address = LOCAL_SERVER.set(database=f"test-{uuid4().hex}")
    yield address
    for name in databases_starting_with(address.database):
        run_sql(LOCAL_SERVER, f'DROP DATABASE "{name}" WITH (FORCE)')


@pytest.fixture(scope="session")
def product_database() -> Iterator[URL]:
    """One database with the product's tables. Tests share it, each with its own organization."""
    address = LOCAL_SERVER.set(database=f"test-{uuid4().hex}")
    upgrade_database(address)
    yield address
    run_sql(LOCAL_SERVER, f'DROP DATABASE "{address.database}" WITH (FORCE)')


@pytest.fixture
def clock() -> Clock:
    return Clock()


class PeopleOfTheTest:
    """Personal mode, but with a new organization for each test, and a stranger beside it."""

    mode = "personal"

    def __init__(self) -> None:
        self.person = Person("person", organization_id=uuid4().hex)
        self.stranger = Person("stranger", organization_id=uuid4().hex)

    def identify(self, request: Request, connection, now) -> Person:
        del connection, now
        return self.stranger if request.headers.get("X-Test-Person") else self.person


@pytest.fixture
def app(product_database, clock) -> Iterator[FastAPI]:
    """The product, used by a person in a new and empty organization."""
    settings = {"APP_MODE": "personal", "DATABASE_URL": full_text(product_database)}
    app = create_app(settings, accounts=PeopleOfTheTest())
    app.state.clock = lambda: clock.now
    yield app
    app.state.engine.dispose()


@pytest.fixture
def client(app) -> TestClient:
    return TestClient(app, base_url="http://127.0.0.1:8000", client=THIS_COMPUTER)


@pytest.fixture
def stranger(app) -> TestClient:
    """The same product, used by a person of another organization."""
    other_client = TestClient(app, base_url="http://127.0.0.1:8000", client=THIS_COMPUTER)
    other_client.headers["X-Test-Person"] = "stranger"
    return other_client

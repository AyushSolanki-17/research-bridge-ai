"""Every address survives values that a careless or hostile caller sends. New routes join by
themselves, because the list comes from the application."""

from collections.abc import Iterator
from urllib.parse import quote

import httpx
import pytest
from test_library import fake_openalex

METHODS = ("get", "post", "put", "patch", "delete")
HOSTILE_IDS = ("nope", "\x00", "' OR 1=1 --", "../../etc/passwd", "9" * 400)
HOSTILE_VALUES = (None, "", "\x00", "a" * 100_000, "<script>", 10**30, -1, True, [], {}, [None])
LEAKS = ("Traceback", "SELECT ", "psycopg", "sqlalchemy", '.py"')


@pytest.fixture
def project(app, client) -> dict:
    app.state.openalex = fake_openalex(lambda _: httpx.Response(404))
    body = {"name": "Lab", "short_name": "LAB", "goal": "Find out", "kind": "both"}
    return client.post("/api/projects", json=body).json()


def _addresses(app) -> Iterator[tuple[str, str, dict[str, object]]]:
    for path, methods in app.openapi()["paths"].items():
        for method in METHODS:
            if method in methods:
                yield method, path, methods[method]


def _fields_of(app, operation: dict) -> list[str]:
    content = operation.get("requestBody", {}).get("content", {})
    schema = content.get("application/json", {}).get("schema", {})
    name = schema.get("$ref", "").rpartition("/")[2]
    return list(app.openapi()["components"]["schemas"].get(name, {}).get("properties", {}))


def _fill(path: str, project_id: str, other: str) -> str:
    for part in path.split("/"):
        if part.startswith("{"):
            is_project = part == "{project_id}"
            path = path.replace(part, quote(project_id if is_project else other, safe=""), 1)
    return path


def _check(response) -> None:
    where = f"{response.request.method} {response.request.url} {response.request.content[:200]!r}"
    assert response.status_code < 500, where
    if response.status_code >= 400:
        assert not [leak for leak in LEAKS if leak in response.text], where


@pytest.mark.parametrize("hostile", HOSTILE_IDS)
def test_no_id_breaks_an_address(client, app, project, hostile):
    for method, path, _ in _addresses(app):
        if "{" in path:
            _check(client.request(method, _fill(path, hostile, hostile)))
            _check(client.request(method, _fill(path, project["id"], hostile)))


def test_no_body_breaks_an_address(client, app, project):
    for method, path, operation in _addresses(app):
        address = _fill(path, project["id"], "nope")
        for value in HOSTILE_VALUES if method != "get" else ():
            _check(client.request(method, address, json=value))
            body = dict.fromkeys(_fields_of(app, operation), value)
            _check(client.request(method, address, json=body))


def test_no_query_breaks_an_address(client, app, project):
    for method, path, operation in _addresses(app):
        names = [one["name"] for one in operation.get("parameters", []) if one["in"] == "query"]
        for hostile in HOSTILE_IDS if names else ():
            address = _fill(path, project["id"], "nope")
            _check(client.request(method, address, params=dict.fromkeys(names, hostile)))

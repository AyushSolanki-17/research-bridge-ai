"""Builds projects, sprints and tickets through the API, for tests about them."""

from itertools import count
from string import ascii_uppercase

from fastapi.testclient import TestClient


class Work:
    """One project, used by one person."""

    _names = count()

    def __init__(self, client: TestClient, kind: str = "both") -> None:
        self.client = client
        number = next(self._names)
        self.short_name = "".join(ascii_uppercase[number // 26**place % 26] for place in range(5))
        new = {"name": "Work", "short_name": self.short_name, "goal": "Try it", "kind": kind}
        self.id = client.post("/api/projects", json=new).json()["id"]
        self.path = f"/api/projects/{self.id}"

    def turn_to(self, kind: str) -> None:
        assert self.client.patch(self.path, json={"kind": kind}).status_code == 200

    def add(self, title="Ticket", side="engineering", checks=("It works",), **fields) -> dict:
        new = {"title": title, "side": side, "checks": list(checks), **fields}
        response = self.client.post(f"{self.path}/tickets", json=new)
        assert response.status_code == 201, response.text
        return response.json()

    def add_sprint(self, title: str) -> dict:
        return self.client.post(f"{self.path}/sprints", json={"title": title}).json()

    def show(self, ticket: dict) -> dict:
        return self.client.get(f"/api/tickets/{ticket['id']}").json()

    def titles(self, **wanted) -> list[str]:
        answer = self.client.get(f"{self.path}/tickets", params=wanted)
        assert answer.status_code == 200, answer.text
        return [ticket["title"] for ticket in answer.json()]

    def sprints(self) -> dict[str, dict]:
        return {s["title"]: s for s in self.client.get(f"{self.path}/sprints").json()}

    def change(self, ticket: dict, **changes):
        body = {"version": self.show(ticket)["version"], **changes}
        return self.client.patch(f"/api/tickets/{ticket['id']}", json=body)

    def move(self, ticket: dict, to: str, before: dict | None = None):
        body = {"to": to, "version": self.show(ticket)["version"]}
        if before:
            body["before"] = before["id"]
        return self.client.post(f"/api/tickets/{ticket['id']}/move", json=body)

    def move_through(self, ticket: dict, *states: str) -> None:
        for state in states:
            response = self.move(ticket, state)
            assert response.status_code == 200, response.text

    def finish(self, ticket: dict) -> None:
        self.move_through(ticket, "in_progress", "review", "done")

    def block(self, ticket: dict, note="Waits for the publisher"):
        body = {"note": note, "version": self.show(ticket)["version"]}
        return self.client.post(f"/api/tickets/{ticket['id']}/block", json=body)

    def unblock(self, ticket: dict):
        version = self.show(ticket)["version"]
        return self.client.delete(f"/api/tickets/{ticket['id']}/block", params={"version": version})

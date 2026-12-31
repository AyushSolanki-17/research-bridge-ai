"""The person who makes a request, and the organization they work in."""

from dataclasses import dataclass

from fastapi import Request
from sqlalchemy import Connection

from research_bridge_server.core.exceptions import Unauthorized
from research_bridge_server.database.engine import transaction


@dataclass(frozen=True, slots=True)
class Person:
    """Services get this as an argument and use only records of its organization."""

    id: str
    organization_id: str
    name: str = "You"
    role: str = "owner"


LOCAL_PERSON = Person(id="local-person", organization_id="local-organization")


def current_person(request: Request) -> Person:
    """Return the signed-in person, or raise Unauthorized when a session is required."""
    accounts = request.app.state.accounts
    if accounts.mode == "personal":
        person: Person | None = accounts.identify(request, None)
        if person is None:
            raise Unauthorized("Sign in to continue.")
        return person
    with transaction(request.app.state.engine) as connection:
        return _identify_with_connection(accounts, request, connection)


def _identify_with_connection(accounts: object, request: Request, connection: Connection) -> Person:
    person: Person | None = accounts.identify(request, connection)  # type: ignore[attr-defined]
    if person is None:
        raise Unauthorized("Sign in to continue.")
    return person

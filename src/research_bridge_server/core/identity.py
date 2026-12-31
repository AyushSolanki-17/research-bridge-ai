"""The person who makes a request, and the organization they work in."""

from dataclasses import dataclass
from datetime import datetime
from typing import Annotated, Protocol

from fastapi import Depends, Request
from sqlalchemy import Connection

from research_bridge_server.core.clock import current_time
from research_bridge_server.core.exceptions import AuthenticationError
from research_bridge_server.database.engine import transaction


@dataclass(frozen=True, slots=True)
class Person:
    """Services get this as an argument and use only records of its organization."""

    id: str
    organization_id: str
    name: str = "You"
    role: str = "owner"


LOCAL_PERSON = Person(id="local-person", organization_id="local-organization")


class Accounts(Protocol):
    """Port: which person makes this request. Each way to sign in answers it."""

    mode: str

    def identify(
        self, request: Request, connection: Connection | None, now: datetime
    ) -> Person | None:
        """Return the person for this request, or None when anonymous."""
        ...


def current_person(request: Request, now: Annotated[datetime, Depends(current_time)]) -> Person:
    """Return the signed-in person. Raises AuthenticationError."""
    accounts: Accounts = request.app.state.accounts
    if accounts.mode == "personal":
        person = accounts.identify(request, None, now)
    else:
        with transaction(request.app.state.engine) as connection:
            person = accounts.identify(request, connection, now)
    if person is None:
        raise AuthenticationError("Sign in to continue.")
    return person

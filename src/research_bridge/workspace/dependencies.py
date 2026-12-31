"""What routes ask for: the person, the time and one open transaction."""

from collections.abc import Iterator
from datetime import datetime
from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy import Connection

from research_bridge.workspace.accounts.person import Person, current_person
from research_bridge.workspace.database.connection import transaction


def current_time() -> datetime:
    """Now, in this computer's time zone, which decides what "today" is."""
    return datetime.now().astimezone()


def request_transaction(request: Request) -> Iterator[Connection]:
    """One transaction for the whole request."""
    with transaction(request.app.state.engine) as connection:
        yield connection


type CurrentPerson = Annotated[Person, Depends(current_person)]
type CurrentTime = Annotated[datetime, Depends(current_time)]
# "function" saves before the answer is sent, so nobody is told about a change that then fails.
type RequestTransaction = Annotated[Connection, Depends(request_transaction, scope="function")]

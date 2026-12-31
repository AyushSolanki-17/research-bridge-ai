"""The person who makes a request, and the organization they work in."""

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Person:
    """Services get this as an argument and use only records of its organization."""

    id: str
    organization_id: str


_LOCAL_PERSON = Person(id="local-person", organization_id="local-organization")


def current_person() -> Person:
    """The one person of the personal version. Routes ask for it, so tests can replace it."""
    return _LOCAL_PERSON

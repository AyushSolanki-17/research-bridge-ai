"""The web addresses of people and their roles. Personal mode has only one person."""

from fastapi import APIRouter

from research_bridge_server.core.dependencies import CurrentPerson
from research_bridge_server.people.dependencies import People
from research_bridge_server.people.models import Role
from research_bridge_server.people.schemas import ChangeRoleRequest, PersonResponse

router = APIRouter(prefix="/api", tags=["people"])


@router.get("/people")
def list_people(person: CurrentPerson, people: People) -> list[PersonResponse]:
    """List people in the organization. Only owners see email addresses."""
    show_email = person.role == Role.OWNER
    return [PersonResponse.of(item, show_email=show_email) for item in people.list_people(person)]


@router.patch("/people/{person_id}")
def change_role(
    person_id: str, body: ChangeRoleRequest, person: CurrentPerson, people: People
) -> PersonResponse:
    """Change a person's role. Owner only."""
    return PersonResponse.of(people.change_role(person, person_id, body.role), show_email=True)


@router.delete("/people/{person_id}", status_code=204)
def remove_person(person_id: str, person: CurrentPerson, people: People) -> None:
    """Remove a person and end all of their sessions immediately. Owner only."""
    people.remove_person(person, person_id)

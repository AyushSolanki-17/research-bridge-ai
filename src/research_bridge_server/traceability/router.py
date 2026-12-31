"""The web addresses of links and traces."""

from typing import Annotated

from fastapi import APIRouter, Depends, Response
from pydantic import BaseModel

from research_bridge_server.core.dependencies import CurrentPerson, CurrentTime, RequestTransaction
from research_bridge_server.projects.router import Projects
from research_bridge_server.traceability.models import (
    Link,
    LinkGroup,
    RecordKind,
    TraceStep,
)
from research_bridge_server.traceability.schemas import NewLink
from research_bridge_server.traceability.service import LinkService

router = APIRouter(prefix="/api", tags=["links"])


class LinkAnswer(BaseModel):
    """A link as the web app shows it."""

    id: str
    project_id: str
    from_kind: RecordKind
    from_id: str
    to_kind: RecordKind
    to_id: str
    meaning: str

    @classmethod
    def of(cls, link: Link) -> "LinkAnswer":
        """Build the answer for a link."""
        return cls(
            id=link.id,
            project_id=link.project_id,
            from_kind=link.from_kind,
            from_id=link.from_id,
            to_kind=link.to_kind,
            to_id=link.to_id,
            meaning=link.meaning,
        )


class LinkItemAnswer(BaseModel):
    """One linked record inside a group."""

    link_id: str | None
    id: str
    title: str
    state: str | None
    direction: str


class LinkGroupAnswer(BaseModel):
    """A group of linked records sharing one kind."""

    kind: RecordKind
    items: list[LinkItemAnswer]

    @classmethod
    def of(cls, group: LinkGroup) -> "LinkGroupAnswer":
        """Build the answer for one group."""
        return cls(
            kind=group.kind,
            items=[
                LinkItemAnswer(
                    link_id=item.link_id,
                    id=item.id,
                    title=item.title,
                    state=item.state,
                    direction=item.direction,
                )
                for item in group.items
            ],
        )


class LinksAnswer(BaseModel):
    """All records linked to one record, grouped by kind."""

    groups: list[LinkGroupAnswer]


class TraceItemAnswer(BaseModel):
    """One record at a step in a trace."""

    id: str
    kind: str
    title: str
    state: str | None
    extended: bool


class TraceStepAnswer(BaseModel):
    """One step in a trace."""

    step: str
    status: str
    items: list[TraceItemAnswer]

    @classmethod
    def of(cls, step: TraceStep) -> "TraceStepAnswer":
        """Build the answer for one trace step."""
        return cls(
            step=step.step,
            status=step.status,
            items=[
                TraceItemAnswer(
                    id=item.id,
                    kind=item.kind,
                    title=item.title,
                    state=item.state,
                    extended=item.extended,
                )
                for item in step.items
            ],
        )


class TraceAnswer(BaseModel):
    """The full trace from a record through the research chain."""

    steps: list[TraceStepAnswer]


def link_service(
    transaction: RequestTransaction,
    person: CurrentPerson,
    now: CurrentTime,
    projects: Projects,
) -> LinkService:
    """Give a route, or another area, the service for this request."""
    return LinkService(transaction, person, now, projects)


type Links = Annotated[LinkService, Depends(link_service)]


@router.get("/{kind}/{record_id}/links")
def list_links(kind: RecordKind, record_id: str, links: Links) -> LinksAnswer:
    """Every record linked to this one, grouped by kind."""
    return LinksAnswer(
        groups=[LinkGroupAnswer.of(group) for group in links.groups_for(kind, record_id)]
    )


@router.post("/projects/{project_id}/links", status_code=201)
def create_link(project_id: str, new: NewLink, links: Links) -> LinkAnswer:
    """Link two records in the same project."""
    return LinkAnswer.of(links.create(project_id, new))


@router.delete("/links/{link_id}", status_code=204)
def delete_link(link_id: str, links: Links) -> Response:
    """Remove a link."""
    links.delete(link_id)
    return Response(status_code=204)


@router.get("/projects/{project_id}/tickets-without-reason")
def tickets_without_reason(project_id: str, links: Links) -> list[dict[str, str]]:
    """List tickets without a reason text or a link to a research reason."""
    return links.tickets_without_reason(project_id)


@router.get("/{kind}/{record_id}/trace")
def trace_record(kind: RecordKind, record_id: str, links: Links) -> TraceAnswer:
    """Follow links through question, paper, decision, experiment, ticket, run, claim, section."""
    return TraceAnswer(steps=[TraceStepAnswer.of(step) for step in links.trace(kind, record_id)])
